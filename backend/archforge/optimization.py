"""Paired, bounded what-if experiments on the local architecture model."""

import math
from dataclasses import dataclass

from .schema import Architecture, NodeType
from .simulation import Simulation, SimulationConfig

OBJECTIVES = {"hourly_cost": -1, "p95_latency_ms": -1, "availability": 1, "throughput_rps": 1}
MAX_EXPECTED = 20000
MAX_TOTAL_ATTEMPTS = 500000
ASSUMPTIONS = [
    "All alternatives use the same seed, traffic schedule, failure windows and observation horizon.",
    "Hourly cost uses observed replica-time and configured per-replica hourly prices. Client nodes are excluded.",
    "P95 covers completed foreground requests, including errors. Availability is the success fraction among completions.",
    "Pareto compares observed cost, P95, availability and successful throughput across these runs. "
    "One seed does not establish statistical significance.",
]


@dataclass
class Proposal:
    node_id: str
    label: str
    updates: dict
    evidence: list[str]
    priority: float


def _check_config(config):
    expected = sum((end - start) * rate for start, end, rate in config.segments())
    if expected > MAX_EXPECTED:
        raise ValueError(f"Comparisons support up to {MAX_EXPECTED} expected arrivals per architecture")


def _observe(graph, config, remaining):
    engine = Simulation(graph, config)
    while engine.env.now < config.duration_s:
        engine.advance(max_events=2048)
        if engine.work > remaining:
            raise ValueError(f"Comparison exceeded the shared budget of {MAX_TOTAL_ATTEMPTS} service attempts")
    result = engine.result()
    node_map = {row["id"]: row for row in result["nodes"]}
    hourly_cost = sum(
        node.config.cost_per_hour * node_map[node.id]["mean_replicas"]
        for node in graph.nodes if node.type != NodeType.CLIENT
    )
    summary = result["summary"]
    metrics = {
        "hourly_cost": hourly_cost, "p95_latency_ms": summary["p95_latency_ms"] if summary["completed"] else None,
        "availability": summary["availability"], "throughput_rps": summary["throughput_rps"],
        "requests": summary["requests"], "completed": summary["completed"],
    }
    return metrics, node_map, engine.work


def _proposals(graph, observed):
    candidates = []
    data_stores = {NodeType.MYSQL, NodeType.POSTGRESQL, NodeType.MONGODB}
    cache_types = {NodeType.REDIS, NodeType.CDN}
    directly_managed = {NodeType.MICROSERVICE, NodeType.WORKER, NodeType.API_GATEWAY, NodeType.REST_API,
                        NodeType.GRAPHQL, NodeType.AUTH, NodeType.KUBERNETES_POD, NodeType.CONTAINER,
                        NodeType.KAFKA, NodeType.RABBITMQ, NodeType.FIREWALL, NodeType.LOAD_BALANCER,
                        NodeType.REDIS} | data_stores
    for node in graph.nodes:
        row, cfg = observed[node.id], node.config
        if row["visits"] < 10:
            continue
        utilization, queue = row["utilization"], row["mean_queue_length"]
        pressure = utilization >= 0.75 or (queue >= 0.25 and utilization >= 0.55)
        reason = (f"{node.label} processed {row['visits']} attempts at {utilization:.1%} utilization "
                  f"with an average queue of {queue:.2f}.")
        priority = utilization + min(1, queue / 10)
        if pressure and node.type in directly_managed:
            if cfg.replicas < 32:
                candidates.append(Proposal(node.id, f"Add a replica to {node.label}",
                    {"replicas": cfg.replicas + 1}, [reason, "The model distributes demand across identical replicas."],
                    priority))
            memory_slots = math.floor(cfg.memory_mb / max(0.001, cfg.request_memory_mb))
            cpu_slots = math.ceil(cfg.cpu_cores)
            current_slots = min(cpu_slots, memory_slots, cfg.connection_pool)
            latency_limited = (current_slots > 0 and cfg.latency_ms > 0 and
                               current_slots * 1000 / cfg.latency_ms < cfg.capacity_rps)
            if (node.type in data_stores and cfg.connection_pool < min(cpu_slots, memory_slots, 256)
                    and latency_limited):
                pool = min(cfg.connection_pool * 2, memory_slots, cpu_slots, 256)
                candidates.append(Proposal(node.id, f"Expand the pool for {node.label}",
                    {"connection_pool": pool}, [reason, "The connection pool limits concurrent database work."],
                    priority + 0.02))
            if cpu_slots < min(cfg.connection_pool, memory_slots, 128) and latency_limited:
                cores = min(cpu_slots + 1, 128)
                price = cfg.cost_per_hour * cores / cfg.cpu_cores
                if price <= 10000:
                    candidates.append(Proposal(node.id, f"Add CPU to {node.label}",
                        {"cpu_cores": cores, "cost_per_hour": price}, [reason,
                         "CPU bounds parallel service. The candidate scales the per-replica price proportionally to cores."],
                        priority - 0.01))
        if node.type in cache_types and row["cache_misses"] >= 5 and cfg.cache_hit_rate < 0.98:
            targets = [observed[e.target] for e in graph.edges if e.source == node.id and
                       e.config.mode in ("dependency", "route")]
            if any(target["utilization"] >= 0.65 or target["mean_queue_length"] >= 0.25 for target in targets):
                rate = min(0.98, cfg.cache_hit_rate + 0.1)
                candidates.append(Proposal(node.id, f"Raise the hit rate at {node.label}",
                    {"cache_hit_rate": rate}, [f"The cache missed {row['cache_misses']} times and its origin saw load.",
                     "This sensitivity test assumes the higher hit rate is achievable at the current configured price."],
                    0.85))
        if (node.type in directly_managed and cfg.replicas > 1 and utilization < 0.3
                and queue < 0.01 and row["failed"] == 0 and cfg.cost_per_hour > 0):
            candidates.append(Proposal(node.id, f"Reduce replicas at {node.label}",
                {"replicas": cfg.replicas - 1}, [reason, "This scenario tests lower cost under the observed demand. "
                "Review redundancy requirements before applying."], 0.65 - utilization))
    return sorted(candidates, key=lambda p: (-p.priority, p.node_id, p.label))


def _change_graph(graph, proposal):
    data = graph.model_dump(mode="json")
    node = next(item for item in data["nodes"] if item["id"] == proposal.node_id)
    changes = []
    for field, after in proposal.updates.items():
        before = node["config"][field]
        if before != after:
            changes.append({"node_id": proposal.node_id, "field": field, "before": before, "after": after})
            node["config"][field] = after
    return Architecture.model_validate(data), changes


def _alternative(key, label, graph, metrics, baseline, changes, evidence):
    delta = {metric: metrics[metric] - baseline[metric] if metrics[metric] is not None and
             baseline[metric] is not None else None for metric in OBJECTIVES}
    return {"id": key, "label": label, "architecture": graph.model_dump(mode="json"),
            "changes": changes, "evidence": evidence, "metrics": metrics, "delta": delta, "pareto": False}


def _frontier(rows):
    # Runs without a completion have no measured P95 or availability.
    measured = [row for row in rows if all(row["metrics"][field] is not None for field in OBJECTIVES)]
    for row in measured:
        row["pareto"] = not any(_dominates(other["metrics"], row["metrics"]) for other in measured if other is not row)


def _dominates(left, right):
    better = False
    for field, direction in OBJECTIVES.items():
        if math.isclose(left[field], right[field], rel_tol=1e-10, abs_tol=1e-10):
            continue
        if direction * (left[field] - right[field]) < 0:
            return False
        better = True
    return better


def _baseline(graph, config):
    _check_config(config)
    metrics, observed, used = _observe(graph, config, MAX_TOTAL_ATTEMPTS)
    baseline = _alternative("baseline", "Baseline", graph, metrics, metrics, [],
                            ["Measured on the supplied architecture before changing its configuration."])
    return baseline, observed, MAX_TOTAL_ATTEMPTS - used


def _report(config, baseline, candidates):
    _frontier([baseline, *candidates])
    return {"seed": config.seed, "baseline": baseline, "candidates": candidates,
            "assumptions": list(ASSUMPTIONS)}


def optimize(architecture, config=None, max_candidates=4):
    if not 1 <= max_candidates <= 6:
        raise ValueError("Choose between one and six optimization candidates")
    graph = Architecture.model_validate(architecture)
    config = SimulationConfig.model_validate(config or {})
    baseline, observed, remaining = _baseline(graph, config)
    candidates = []
    for index, proposal in enumerate(_proposals(graph, observed)[:max_candidates], 1):
        modified, changes = _change_graph(graph, proposal)
        metrics, _, used = _observe(modified, config, remaining)
        remaining -= used
        candidates.append(_alternative(f"candidate-{index}", proposal.label, modified, metrics,
                                       baseline["metrics"], changes, proposal.evidence))
    if not candidates:
        baseline["evidence"].append("No eligible sizing, pooling or cache change met the observed workload thresholds.")
    return _report(config, baseline, candidates)


def compare(baseline_graph, candidate_graph, config=None):
    graph = Architecture.model_validate(baseline_graph)
    modified = Architecture.model_validate(candidate_graph)
    config = SimulationConfig.model_validate(config or {})
    baseline, _, remaining = _baseline(graph, config)
    metrics, _, _ = _observe(modified, config, remaining)
    original = {node.id: node for node in graph.nodes}
    changes = []
    for node in modified.nodes:
        if node.id in original:
            previous = original[node.id].config.model_dump()
            for field, after in node.config.model_dump().items():
                if previous[field] != after:
                    changes.append({"node_id": node.id, "field": field, "before": previous[field], "after": after})
    evidence = [f"Baseline contains {len(graph.nodes)} nodes and {len(graph.edges)} edges. "
                f"The supplied candidate contains {len(modified.nodes)} nodes and {len(modified.edges)} edges.",
                f"{len(changes)} configuration fields changed on nodes present in both graphs."]
    candidate = _alternative("candidate-1", modified.name, modified, metrics, baseline["metrics"], changes, evidence)
    return _report(config, baseline, [candidate])
