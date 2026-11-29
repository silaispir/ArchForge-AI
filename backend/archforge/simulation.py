"""Seeded, local discrete-event model. All time inside the event loop is in seconds."""

from __future__ import annotations

import hashlib
import math
import random
from collections import deque
from dataclasses import dataclass, field
from typing import Literal

import simpy
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .schema import Architecture


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class RateSegment(StrictModel):
    time_s: float = Field(ge=0, le=86400)
    rps: float = Field(ge=0, le=10000)


class FailureWindow(StrictModel):
    node_id: str = Field(min_length=1, max_length=128)
    start_s: float = Field(ge=0)
    duration_s: float = Field(gt=0)
    kind: Literal["outage", "latency_spike", "packet_loss", "capacity_loss"] = "outage"
    severity: float = Field(default=1, ge=0, le=1)


class SimulationConfig(StrictModel):
    duration_s: float = Field(default=60, ge=0.1, le=86400)
    arrival_rps: float = Field(default=50, ge=0, le=10000)
    arrival_pattern: Literal["poisson", "burst", "custom"] = "poisson"
    seed: int = Field(default=42, ge=0, le=2147483647)
    sample_interval_s: float = Field(default=1, ge=0.01, le=86400)
    burst_multiplier: float = Field(default=4, ge=1, le=50)
    burst_period_s: float = Field(default=10, ge=0.5, le=86400)
    custom_rates: list[RateSegment] = Field(default_factory=list, max_length=256)
    failures: list[FailureWindow] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def check_workload(self):
        if self.arrival_pattern == "custom" and not self.custom_rates:
            raise ValueError("Custom traffic requires at least one rate segment")
        times = [segment.time_s for segment in self.custom_rates]
        if times != sorted(set(times)) or any(t >= self.duration_s for t in times):
            raise ValueError("Custom segment times must increase and precede the run end")
        if any(window.start_s >= self.duration_s for window in self.failures):
            raise ValueError("Failure windows must start before the run ends")
        if math.ceil(self.duration_s / self.sample_interval_s) > 2000:
            raise ValueError("Choose a sample interval that yields at most 2000 samples")
        expected = sum((end - start) * rate for start, end, rate in self.segments())
        if expected > 100000:
            raise ValueError("Workload exceeds 100000 expected arrivals")
        return self

    def segments(self):
        if self.arrival_pattern == "burst":
            start = 0.0
            while start < self.duration_s:
                high_end = min(start + self.burst_period_s * 0.2, self.duration_s)
                end = min(start + self.burst_period_s, self.duration_s)
                yield start, high_end, self.arrival_rps * self.burst_multiplier
                if end > high_end:
                    yield high_end, end, self.arrival_rps
                start = end
        elif self.arrival_pattern == "custom":
            start, rate = 0.0, self.arrival_rps
            for segment in self.custom_rates:
                if start < segment.time_s:
                    yield start, segment.time_s, rate
                start, rate = segment.time_s, segment.rps
            yield start, self.duration_s, rate
        else:
            yield 0.0, self.duration_s, self.arrival_rps


def percentile(sorted_values, probability):
    """Linearly interpolate order statistics, including the single-observation case."""
    if not sorted_values:
        return 0.0
    rank = (len(sorted_values) - 1) * probability
    lower = math.floor(rank)
    upper = math.ceil(rank)
    return sorted_values[lower] + (rank - lower) * (sorted_values[upper] - sorted_values[lower])


def wilson_interval(successes, total):
    if total == 0:
        return [0.0, 1.0]
    z = 1.95996398454
    proportion = successes / total
    denominator = 1 + z * z / total
    center = proportion + z * z / (2 * total)
    offset = z * math.sqrt((proportion * (1 - proportion) + z * z / (4 * total)) / total)
    return [max(0, (center - offset) / denominator), min(1, (center + offset) / denominator)]


@dataclass
class Request:
    number: int
    visits: int = 0
    feedback: set = field(default_factory=set)


class Station:
    """Resizable FIFO server pool backed by SimPy events and time-weighted gauges."""

    def __init__(self, env, node):
        self.env = env
        self.id = node["id"]
        self.kind = node["type"]
        self.config = node["config"]
        cfg = self.config
        self.replicas = cfg.get("replicas", 1)
        self.base_replicas = self.replicas
        cpu_cores = cfg["cpu_cores"]
        self.slots_per_replica = min(
            math.ceil(cpu_cores),
            cfg.get("connection_pool", 32),
            math.floor(cfg.get("memory_mb", 512) / max(0.001, cfg.get("request_memory_mb", 8))),
        )
        self.mean_service_s = max(
            cfg.get("latency_ms", 10) / 1000 * max(1, self.slots_per_replica / max(0.001, cpu_cores)),
            self.slots_per_replica / max(0.001, cfg.get("capacity_rps", 100)),
        )
        self.capacity_factor = 1.0
        self.queue = deque()
        self.busy = self.visits = self.completed = self.failed = self.dropped = 0
        self.max_queue = self.admitted = self.cache_hits = self.cache_misses = 0
        self.consecutive_failures = self.breaker_trips = self.rate_limited = 0
        self.last_update = self.busy_area = self.queue_area = self.slot_area = 0.0
        self.replica_area = 0.0
        self.saturated_area = self.wait_sum = self.breaker_until = 0.0
        self.next_route = 0
        self.weights = {}
        self.local_windows = []
        self.active_routes = 0
        self.rate_tokens = max(1.0, cfg.get("rate_limit_rps") or 0)
        self.rate_update = 0.0

    @property
    def slots(self):
        return math.floor(self.slots_per_replica * self.replicas * self.capacity_factor)

    def account(self):
        now = self.env.now
        elapsed = now - self.last_update
        if elapsed:
            self.busy_area += self.busy * elapsed
            self.replica_area += self.replicas * elapsed
            self.queue_area += len(self.queue) * elapsed
            # Existing work may drain when the pool shrinks.
            self.slot_area += max(self.busy, self.slots) * elapsed
            if self.busy >= self.slots and (self.busy or self.queue):
                self.saturated_area += elapsed
            self.last_update = now

    def grant_waiters(self):
        while self.queue and self.busy < self.slots:
            event = self.queue.popleft()
            self.busy += 1
            event.succeed()

    def acquire(self):
        self.account()
        if self.busy >= self.slots and len(self.queue) >= self.config.get("queue_capacity", 128):
            return None
        event = self.env.event()
        self.queue.append(event)
        self.grant_waiters()
        self.max_queue = max(self.max_queue, len(self.queue))
        return event

    def release(self):
        self.account()
        self.busy -= 1
        self.grant_waiters()

    def observe_outcome(self, outcome):
        if outcome == "ok":
            self.completed += 1
            self.consecutive_failures = 0
            return
        self.failed += 1
        self.dropped += outcome in ("dropped", "rate_limited")
        if outcome == "breaker_open":
            return
        self.consecutive_failures += 1
        threshold = self.config.get("breaker_threshold", 0)
        if threshold and self.consecutive_failures >= threshold:
            self.breaker_until = self.env.now + self.config.get("breaker_recovery_ms", 1000) / 1000
            self.consecutive_failures = 0
            self.breaker_trips += 1

    def allow_rate(self):
        rate = self.config.get("rate_limit_rps")
        if not rate:
            return True
        self.rate_tokens = min(max(1, rate), self.rate_tokens + (self.env.now - self.rate_update) * rate)
        self.rate_update = self.env.now
        if self.rate_tokens < 1:
            self.rate_limited += 1
            return False
        self.rate_tokens -= 1
        return True

    def snapshot(self, elapsed):
        self.account()
        return {
            "id": self.id, "visits": self.visits, "completed": self.completed, "failed": self.failed,
            "dropped": self.dropped, "utilization": self.busy_area / self.slot_area if self.slot_area else 0,
            "mean_queue_length": self.queue_area / elapsed if elapsed else 0,
            "max_queue_length": self.max_queue, "queue_length": len(self.queue),
            "busy": self.busy, "slots": self.slots, "replicas": self.replicas,
            "mean_replicas": self.replica_area / elapsed if elapsed else self.replicas,
            "avg_wait_ms": 1000 * self.wait_sum / self.admitted if self.admitted else 0,
            "saturation": self.saturated_area / elapsed if elapsed else 0,
            "cache_hits": self.cache_hits, "cache_misses": self.cache_misses,
            "breaker_trips": self.breaker_trips, "rate_limited": self.rate_limited,
        }


class Simulation:
    """Observe the system until duration_s. Unfinished requests remain explicitly in flight."""

    def __init__(self, architecture, config=None):
        architecture = Architecture.model_validate(architecture).model_dump(mode="json")
        self.config = SimulationConfig.model_validate(config or {})
        self.env = simpy.Environment()
        self.rng = random.Random(self.config.seed)
        self.arrival_rng = random.Random(self.config.seed ^ 0x9E3779B9)
        self.route_rng = random.Random(self.config.seed ^ 0x85EBCA6B)
        self.stations = {n["id"]: Station(self.env, n) for n in architecture["nodes"]}
        if not self.stations:
            raise ValueError("A simulation needs at least one node")
        self.edges = {key: [] for key in self.stations}
        downstream = set()
        for edge in architecture["edges"]:
            source, target = edge["source"], edge["target"]
            if source not in self.stations or target not in self.stations:
                raise ValueError("Edge endpoints must exist in the architecture")
            self.edges[source].append(edge)
            if edge.get("config", {}).get("mode") != "feedback":
                downstream.add(target)
        clients = [station.id for station in self.stations.values() if station.kind == "client"]
        self.entries = clients or [key for key in self.stations if key not in downstream] or [next(iter(self.stations))]
        for window in self.config.failures:
            if window.node_id not in self.stations:
                raise ValueError(f"Unknown failure target {window.node_id}")
            self.stations[window.node_id].local_windows.append(window)
        self.requests = self.succeeded = self.failed = self.dropped = self.timeouts = self.retries = 0
        self.async_calls = self.async_failed = self.async_in_flight = self.work = 0
        self.latencies = []
        self.samples = []
        self.previous = (0, 0, 0, 0.0, 0.0, 0.0)
        self.next_sample = min(self.config.duration_s, self.config.sample_interval_s)
        self.env.process(self._arrivals())
        for station in self.stations.values():
            if any(w.kind == "capacity_loss" for w in station.local_windows):
                self.env.process(self._change_capacity(station))
        if any((n.config.get("autoscale_max_replicas") or 1) > n.replicas for n in self.stations.values()):
            self.env.process(self._autoscale())

    def _arrivals(self):
        for start, end, rate in self.config.segments():
            if start > self.env.now:
                yield self.env.timeout(start - self.env.now)
            if rate <= 0:
                continue
            while True:
                interval = self.arrival_rng.expovariate(rate)
                if self.env.now + interval >= end:
                    break
                yield self.env.timeout(interval)
                self.requests += 1
                if self.requests > 110000:
                    raise ValueError("Simulation reached the 110000-arrival execution limit")
                if self.requests - self.succeeded - self.failed > 12000:
                    raise ValueError("Simulation reached the 12000 concurrent arrival limit")
                request = Request(self.requests)
                entry = self.entries[(request.number - 1) % len(self.entries)]
                self.env.process(self._request(entry, request))

    def _change_capacity(self, station):
        windows = [w for w in station.local_windows if w.kind == "capacity_loss"]
        boundaries = sorted({t for w in windows for t in (w.start_s, w.start_s + w.duration_s)})
        for boundary in boundaries:
            yield self.env.timeout(max(0, boundary - self.env.now))
            station.account()
            station.capacity_factor = math.prod(
                1 - w.severity for w in windows if w.start_s <= boundary < w.start_s + w.duration_s
            )
            station.grant_waiters()

    def _autoscale(self):
        while self.env.now < self.config.duration_s:
            yield self.env.timeout(1)
            for station in self.stations.values():
                maximum = station.config.get("autoscale_max_replicas") or station.base_replicas
                if station.queue and station.replicas < maximum:
                    station.account()
                    station.replicas += 1
                    station.grant_waiters()

    def _request(self, entry, request):
        start = self.env.now
        outcome = yield from self._visit(entry, request, ())
        if outcome == "ok":
            self.succeeded += 1
        else:
            self.failed += 1
            self.dropped += outcome in ("dropped", "rate_limited")
        self.latencies.append(1000 * (self.env.now - start))

    def _service(self, station):
        now = self.env.now
        cfg = station.config
        if station.breaker_until > now:
            return "breaker_open"
        if station.slots_per_replica == 0:
            return "dropped"
        if not station.allow_rate():
            return "rate_limited"
        active = [w for w in station.local_windows if w.start_s <= now < w.start_s + w.duration_s]
        if any(w.kind == "outage" for w in active):
            return "unavailable"
        if any(w.kind == "packet_loss" and self.rng.random() < w.severity for w in active):
            return "dropped"
        if self.rng.random() >= cfg.get("availability", 1):
            return "unavailable"
        permit = station.acquire()
        if permit is None:
            return "dropped"
        deadline = now + cfg.get("timeout_ms", 3000) / 1000
        if not permit.triggered:
            yield permit | self.env.timeout(deadline - now)
            if not permit.triggered:
                station.account()
                station.queue.remove(permit)
                return "timeout"
        station.admitted += 1
        station.wait_sum += self.env.now - now
        try:
            active = [w for w in station.local_windows if w.start_s <= self.env.now < w.start_s + w.duration_s]
            if any(w.kind == "outage" for w in active):
                return "unavailable"
            mean = station.mean_service_s * math.prod(1 + 9 * w.severity for w in active if w.kind == "latency_spike")
            cv = cfg.get("latency_cv", 0)
            service = self.rng.gammavariate(1 / cv ** 2, mean * cv ** 2) if cv >= 1e-7 else mean
            finish = self.env.now + service
            next_outage = min((w.start_s for w in station.local_windows
                               if w.kind == "outage" and w.start_s > self.env.now), default=math.inf)
            stop = min(finish, deadline, next_outage)
            yield self.env.timeout(max(0, stop - self.env.now))
            if next_outage == stop:
                return "unavailable"
            if finish > deadline:
                return "timeout"
            return "failed" if self.rng.random() < cfg.get("failure_probability", 0) else "ok"
        finally:
            station.release()

    def _select_route(self, station, edges, request):
        strategy = station.config.get("balancing", "round_robin")
        if strategy == "random":
            return self.route_rng.choice(edges)
        if strategy == "least_connections":
            return min(edges, key=lambda e: self.stations[e["target"]].active_routes)
        if strategy == "consistent_hashing":
            # Rendezvous hashing gives repeat clients affinity across membership changes.
            client = request.number % 1024
            return max(edges, key=lambda e: hashlib.blake2b(
                f"{client}/{e['target']}".encode(), digest_size=8).digest())
        if strategy == "weighted_round_robin":
            total = 0.0
            for edge in edges:
                weight = edge.get("config", {}).get("weight", 1)
                station.weights[edge["id"]] = station.weights.get(edge["id"], 0.0) + weight
                total += weight
            chosen = max(edges, key=lambda e: station.weights[e["id"]])
            station.weights[chosen["id"]] -= total
            return chosen
        chosen = edges[station.next_route % len(edges)]
        station.next_route += 1
        return chosen

    def _deliver(self, edge, request, path):
        target = self.stations[edge["target"]]
        target.active_routes += 1
        try:
            delay = edge.get("config", {}).get("latency_ms", 0) / 1000
            if delay:
                yield self.env.timeout(delay)
            return (yield from self._visit(target.id, request, path))
        finally:
            target.active_routes -= 1

    def _background(self, edge, request, path):
        self.async_calls += 1
        self.async_in_flight += 1
        if self.async_in_flight > 5000:
            raise ValueError("Simulation reached the 5000 concurrent background call limit")
        outcome = yield from self._deliver(edge, request, path)
        self.async_in_flight -= 1
        self.async_failed += outcome != "ok"

    def _visit(self, node_id, request, path):
        if node_id in path or len(path) >= 128 or request.visits >= 512:
            return "graph_limit"
        station = self.stations[node_id]
        request.visits += 1
        path = (*path, node_id)
        for attempt in range(1 + (station.config.get("retries") or 0)):
            self.work += 1
            if self.work > 1000000:
                raise ValueError("Simulation reached the 1000000 service-attempt execution limit")
            station.visits += 1
            outcome = yield from self._service(station)
            station.observe_outcome(outcome)
            self.timeouts += outcome == "timeout"
            if outcome == "ok":
                break
            if outcome == "breaker_open" or attempt >= (station.config.get("retries") or 0):
                return outcome
            self.retries += 1
            yield self.env.timeout(0.01 * 2 ** min(attempt, 5))
        if station.kind in ("redis", "cdn"):
            if self.rng.random() < station.config.get("cache_hit_rate", 0):
                station.cache_hits += 1
                return "ok"
            station.cache_misses += 1
        routes, dependencies = [], []
        for edge in self.edges[node_id]:
            mode = edge.get("config", {}).get("mode", "dependency")
            if mode == "async":
                self.env.process(self._background(edge, request, path))
            elif mode == "feedback":
                if edge["id"] not in request.feedback:
                    request.feedback.add(edge["id"])
                    self.env.process(self._background(edge, request, ()))
            elif mode == "route" or station.kind == "load_balancer":
                routes.append(edge)
            else:
                dependencies.append(edge)
        if routes:
            dependencies.append(self._select_route(station, routes, request))
        for edge in dependencies:
            outcome = yield from self._deliver(edge, request, path)
            if outcome != "ok":
                return outcome
        return "ok"

    def advance(self, max_events=None):
        """Advance up to a sample boundary or event budget, preserving the seeded path."""
        if self.env.now >= self.config.duration_s:
            return True
        if max_events is not None:
            for _ in range(max_events):
                if self.env.peek() >= self.next_sample:
                    break
                self.env.step()
            else:
                return False
        self.env.run(until=self.next_sample)
        now = self.env.now
        for station in self.stations.values():
            station.account()
        previous_requests, successes, failures, busy, slots, queues = self.previous
        busy_total = sum(n.busy_area for n in self.stations.values())
        slots_total = sum(n.slot_area for n in self.stations.values())
        queue_total = sum(n.queue_area for n in self.stations.values())
        interval = now - (self.samples[-1]["time_s"] if self.samples else 0)
        new_success = self.succeeded - successes
        completed = new_success + self.failed - failures
        latencies = sorted(self.latencies[successes + failures:])
        self.samples.append({
            "time_s": now, "arrivals": self.requests - previous_requests,
            "throughput_rps": new_success / interval,
            "error_rate": (self.failed - failures) / completed if completed else 0,
            "p95_latency_ms": percentile(latencies, 0.95),
            "mean_queue_length": (queue_total - queues) / interval,
            "utilization": (busy_total - busy) / (slots_total - slots) if slots_total > slots else 0,
            "in_flight": self.requests - self.succeeded - self.failed,
        })
        self.previous = self.requests, self.succeeded, self.failed, busy_total, slots_total, queue_total
        self.next_sample = min(self.config.duration_s, (len(self.samples) + 1) * self.config.sample_interval_s)
        return True

    def result(self):
        elapsed = self.env.now
        completed = self.succeeded + self.failed
        latency = sorted(self.latencies)
        nodes = [station.snapshot(elapsed) for station in self.stations.values()]
        return {
            "seed": self.config.seed, "elapsed_s": elapsed, "config": self.config.model_dump(),
            "summary": {
                "requests": self.requests, "succeeded": self.succeeded, "failed": self.failed,
                "completed": completed, "in_flight": self.requests - completed,
                "dropped": self.dropped, "timeouts": self.timeouts, "retries": self.retries,
                "async_calls": self.async_calls, "async_failed": self.async_failed,
                "avg_latency_ms": sum(latency) / completed if completed else 0,
                "p50_latency_ms": percentile(latency, 0.5), "p95_latency_ms": percentile(latency, 0.95),
                "p99_latency_ms": percentile(latency, 0.99),
                "throughput_rps": self.succeeded / elapsed if elapsed else 0,
                "error_rate": self.failed / completed if completed else 0,
                "availability": self.succeeded / completed if completed else None,
                "availability_ci95": wilson_interval(self.succeeded, completed),
                "saturation": max(n["saturation"] for n in nodes),
            },
            "samples": list(self.samples), "nodes": nodes,
        }

    def run(self):
        while self.env.now < self.config.duration_s:
            self.advance()
        return self.result()


def run_simulation(architecture, config=None):
    return Simulation(architecture, config).run()
