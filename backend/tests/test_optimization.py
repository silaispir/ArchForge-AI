import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from archforge.optimization import compare, optimize
from archforge.optimization_api import router


def node(key="api", kind="microservice", **config):
    return {"id": key, "type": kind, "label": key, "config": {
        "cpu_cores": 1, "latency_ms": 20, "latency_cv": 0, "capacity_rps": 1000,
        "cost_per_hour": 0.2, **config,
    }}


def graph(*nodes, edges=()):
    return {"name": "Experiment", "nodes": list(nodes), "edges": list(edges)}


WORKLOAD = {"duration_s": 12, "arrival_rps": 90, "seed": 42}


def test_paired_sizing_sweep_preserves_input_and_replays():
    original = graph(node())
    output = optimize(original, WORKLOAD)
    assert output == optimize(original, WORKLOAD)
    assert "replicas" not in original["nodes"][0]["config"]
    baseline = output["baseline"]
    assert baseline["metrics"]["hourly_cost"] == pytest.approx(0.2)
    for candidate in output["candidates"]:
        assert candidate["evidence"] and candidate["changes"]
        assert candidate["metrics"]["requests"] == baseline["metrics"]["requests"]
        assert candidate["delta"]["hourly_cost"] == pytest.approx(0.2)
        assert candidate["delta"]["throughput_rps"] > 0
        assert candidate["delta"]["availability"] > 0
        replay = compare(original, candidate["architecture"], WORKLOAD)
        assert replay["candidates"][0]["metrics"] == candidate["metrics"]
    changes = {item["changes"][0]["field"] for item in output["candidates"]}
    assert changes == {"replicas", "cpu_cores"}
    assert baseline["pareto"] and any(item["pareto"] for item in output["candidates"])


def test_db_pool_only_when_binding_and_cache_origin_evidence():
    db = node("db", "postgresql", cpu_cores=4, connection_pool=1)
    original = graph(node("cache", "redis", latency_ms=1, cache_hit_rate=0.1), db,
                     edges=[{"id": "origin", "source": "cache", "target": "db"}])
    output = optimize(original, WORKLOAD, max_candidates=6)
    changes = {item["changes"][0]["field"]: item for item in output["candidates"]}
    assert changes["connection_pool"]["delta"]["throughput_rps"] > 0
    assert changes["connection_pool"]["delta"]["hourly_cost"] == pytest.approx(0)
    assert changes["cache_hit_rate"]["changes"][0]["node_id"] == "cache"
    assert "cpu_cores" not in changes


def test_cost_uses_observed_replica_time_and_idle_nodes_are_excluded_from_sizing():
    original = graph(node(autoscale_max_replicas=3))
    report = compare(original, original, WORKLOAD)
    assert 0.2 < report["baseline"]["metrics"]["hourly_cost"] < 0.6
    assert report["baseline"]["pareto"] and report["candidates"][0]["pareto"]
    assert all(value == 0 for value in report["candidates"][0]["delta"].values())
    idle = optimize(original, {**WORKLOAD, "arrival_rps": 0})
    assert idle["candidates"] == []
    assert idle["baseline"]["metrics"]["p95_latency_ms"] is None
    assert not idle["baseline"]["pareto"]


def test_dominance_and_scaledown_at_equal_service_quality():
    original = graph(node(replicas=3, latency_ms=1, cost_per_hour=0.3))
    report = optimize(original, {**WORKLOAD, "arrival_rps": 4})
    candidate, = report["candidates"]
    assert candidate["changes"] == [{"node_id": "api", "field": "replicas", "before": 3, "after": 2}]
    assert candidate["delta"]["hourly_cost"] == pytest.approx(-0.3)
    assert candidate["pareto"]
    assert not report["baseline"]["pareto"]


def test_api_bounds_shape_and_shared_failures():
    app = FastAPI()
    app.include_router(router)
    original = graph(node())
    with TestClient(app) as client:
        payload = {"architecture": original, "config": WORKLOAD, "max_candidates": 1}
        response = client.post("/api/optimize", json=payload)
        assert response.status_code == 200
        assert len(response.json()["candidates"]) == 1
        assert client.post("/api/optimize", json={**payload, "max_candidates": 7}).status_code == 422
        too_large = {**WORKLOAD, "duration_s": 1000}
        assert client.post("/api/optimize", json={**payload, "config": too_large}).status_code == 422
        different = graph(node("other"))
        pair = {"baseline": original, "candidate": different, "config": WORKLOAD}
        assert client.post("/api/compare", json=pair).status_code == 200
        impaired = {**WORKLOAD, "failures": [{"node_id": "api", "start_s": 0, "duration_s": 1}]}
        assert client.post("/api/compare", json={**pair, "config": impaired}).status_code == 422
