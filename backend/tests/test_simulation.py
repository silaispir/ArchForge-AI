import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import given, settings, strategies as st
from pydantic import ValidationError

from archforge.simulation import Simulation, SimulationConfig, run_simulation
from archforge.simulation_api import router


def node(key, kind="microservice", **config):
    return {"id": key, "label": key, "type": kind,
            "config": {"latency_ms": 1, "latency_cv": 0, "capacity_rps": 10000, **config}}


def edge(source, target, mode="dependency", **config):
    return {"id": f"{source}_{target}", "source": source, "target": target,
            "config": {"mode": mode, "latency_ms": 0, **config}}


def architecture(*nodes, edges=()):
    return {"nodes": nodes, "edges": edges}


def test_mm1_agrees_with_analytic_sojourn_and_utilization():
    # M/M/1 with arrival rate 50/s and service rate 100/s gives E[T]=20ms and rho=0.5.
    graph = architecture(node("server", cpu_cores=1, capacity_rps=100, latency_ms=10,
                              latency_cv=1, queue_capacity=2000, timeout_ms=10000))
    result = run_simulation(graph, {"duration_s": 850, "sample_interval_s": 10,
                                    "arrival_rps": 50, "seed": 2026})
    assert result["summary"]["avg_latency_ms"] == pytest.approx(20, rel=0.06)
    assert result["nodes"][0]["utilization"] == pytest.approx(0.5, abs=0.02)
    assert result["summary"]["throughput_rps"] == pytest.approx(50, rel=0.03)
    assert result["summary"]["failed"] == 0


@given(seed=st.integers(0, 20000), rps=st.integers(1, 100),
       queue=st.integers(0, 5), fail=st.sampled_from([0, 0.1, 0.9]))
@settings(max_examples=15, deadline=None)
def test_seeded_run_invariants_and_step_independence(seed, rps, queue, fail):
    graph = architecture(node("server", cpu_cores=1, latency_ms=15, queue_capacity=queue,
                              failure_probability=fail, timeout_ms=25))
    config = {"duration_s": 2, "sample_interval_s": 0.25, "seed": seed, "arrival_rps": rps}
    result = run_simulation(graph, config)
    split = Simulation(graph, config)
    while split.env.now < split.config.duration_s:
        split.advance(max_events=7)
    assert result == split.result()
    summary = result["summary"]
    assert summary["requests"] == summary["completed"] + summary["in_flight"]
    assert summary["completed"] == summary["succeeded"] + summary["failed"]
    assert 0 <= summary["dropped"] <= summary["failed"]
    assert 0 <= summary["p50_latency_ms"] <= summary["p95_latency_ms"] <= summary["p99_latency_ms"]
    assert sum(row["arrivals"] for row in result["samples"]) == summary["requests"]
    assert result["nodes"][0]["max_queue_length"] <= queue
    assert 0 <= result["nodes"][0]["utilization"] <= 1.00000001


def test_cache_network_and_async_work():
    graph = architecture(node("cache", "redis", cache_hit_rate=1), node("db"), edges=[edge("cache", "db")])
    result = run_simulation(graph, {"duration_s": 4})
    assert result["nodes"][0]["cache_hits"] == result["summary"]["succeeded"]
    assert result["nodes"][1]["visits"] == 0
    graph["nodes"][0]["config"]["cache_hit_rate"] = 0
    graph["edges"][0]["config"]["latency_ms"] = 20
    result = run_simulation(graph, {"duration_s": 4})
    assert result["summary"]["p50_latency_ms"] == pytest.approx(22)
    graph["edges"][0]["config"]["mode"] = "async"
    graph["nodes"][1]["config"]["failure_probability"] = 1
    result = run_simulation(graph, {"duration_s": 4})
    assert result["summary"]["p50_latency_ms"] == pytest.approx(1)
    assert result["summary"]["failed"] == 0 and result["summary"]["async_failed"] > 0


@pytest.mark.parametrize("strategy", ["round_robin", "least_connections", "random",
                                     "weighted_round_robin", "consistent_hashing"])
def test_balancing_selects_one_route(strategy):
    graph = architecture(node("lb", "load_balancer", balancing=strategy),
                         node("a", latency_ms=10), node("b", latency_ms=10),
                         edges=[edge("lb", "a", "route", weight=3), edge("lb", "b", "route")])
    result = run_simulation(graph, {"duration_s": 5, "arrival_rps": 100})
    lb, a, b = result["nodes"]
    assert a["visits"] + b["visits"] == lb["completed"]
    assert min(a["visits"], b["visits"]) > 0
    if strategy == "round_robin":
        assert abs(a["visits"] - b["visits"]) <= 1
    if strategy == "weighted_round_robin":
        assert abs(a["visits"] - 3 * b["visits"]) <= 2


def test_failure_recovers_and_breaker_limits_retries():
    graph = architecture(node("api", retries=2, breaker_threshold=2, breaker_recovery_ms=80))
    result = run_simulation(graph, {
        "duration_s": 5, "arrival_rps": 100, "sample_interval_s": 1,
        "failures": [{"node_id": "api", "start_s": 1, "duration_s": 2}],
    })
    assert result["samples"][2]["throughput_rps"] == 0
    assert result["samples"][-1]["throughput_rps"] > 30
    assert result["summary"]["retries"] > 0
    assert result["nodes"][0]["breaker_trips"] > 0


def test_capacity_loss_timeouts_and_autoscaling():
    graph = architecture(node("worker", cpu_cores=1, latency_ms=20, timeout_ms=100,
                              autoscale_max_replicas=4))
    config = {"duration_s": 7, "arrival_rps": 100,
              "failures": [{"node_id": "worker", "start_s": 1, "duration_s": 2,
                            "kind": "capacity_loss"}]}
    result = run_simulation(graph, config)
    assert result["summary"]["timeouts"] > 0
    assert result["nodes"][0]["replicas"] > 1
    assert result["samples"][-1]["throughput_rps"] > result["samples"][2]["throughput_rps"]


def test_custom_and_burst_arrivals_and_bounds():
    graph = architecture(node("a"))
    config = {"duration_s": 10, "arrival_rps": 0, "arrival_pattern": "custom",
              "custom_rates": [{"time_s": 3, "rps": 100}, {"time_s": 7, "rps": 0}]}
    result = run_simulation(graph, config)
    arrivals = [sample["arrivals"] for sample in result["samples"]]
    assert arrivals[:3] == arrivals[7:] == [0, 0, 0]
    assert min(arrivals[3:7]) > 30
    config.update(arrival_pattern="burst", arrival_rps=40, burst_period_s=5, burst_multiplier=5)
    result = run_simulation(graph, config)
    assert result["samples"][0]["arrivals"] > result["samples"][1]["arrivals"] * 2
    with pytest.raises(ValidationError):
        SimulationConfig(duration_s=1000, arrival_rps=1000)
    with pytest.raises(ValueError, match="Unknown failure target"):
        Simulation(graph, {"failures": [{"node_id": "absent", "start_s": 0, "duration_s": 1}]})


def test_job_controls_websocket_and_input_errors():
    app = FastAPI()
    app.include_router(router)
    graph = architecture(node("service"))
    with TestClient(app) as client:
        assert client.post("/api/simulations", json={"architecture": {"nodes": []}}).status_code == 422
        payload = {"architecture": graph, "config": {"duration_s": 12, "sample_interval_s": 0.25}}
        response = client.post("/api/simulations", json=payload)
        assert response.status_code == 202
        url = "/api/simulations/" + response.json()["id"]
        paused = client.post(url + "/pause").json()
        assert paused["status"] == "paused"
        time.sleep(0.1)
        assert client.get(url).json() == paused
        with client.websocket_connect(url + "/ws") as socket:
            assert socket.receive_json()["status"] == "paused"
            assert client.post(url + "/resume").json()["status"] == "running"
            while True:
                update = socket.receive_json()
                if update["status"] == "completed":
                    break
            assert update["progress"] == 1
            assert update["result"] == run_simulation(graph, payload["config"])
        assert client.post(url + "/cancel").status_code == 409
        second = client.post("/api/simulations", json=payload).json()
        cancel_url = f"/api/simulations/{second['id']}/cancel"
        assert client.post(cancel_url).json()["status"] == "cancelled"
        assert client.post(cancel_url).json()["status"] == "cancelled"
        assert client.get("/api/simulations/missing").status_code == 404
