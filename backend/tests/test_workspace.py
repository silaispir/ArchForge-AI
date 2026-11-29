from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, strategies as st

from archforge.analysis import analyze
from archforge.app import create_app
from archforge.schema import Architecture
from archforge.templates import list_templates


@pytest.fixture
def client(tmp_path):
    url = "sqlite:///" + (tmp_path / "db.sqlite").as_posix()
    with TestClient(create_app(url)) as instance:
        yield instance


def test_autosave_uses_compare_and_set_and_keeps_revisions(client):
    seed = client.get("/api/projects/commerce-demo")
    assert seed.status_code == 200
    original = seed.json()["architecture"]
    payloads = [
        {"expected_revision": 1, "architecture": {**original, "name": name}}
        for name in ("Editor one", "Editor two")
    ]
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda payload: client.put("/api/projects/commerce-demo", json=payload), payloads))
    assert sorted(result.status_code for result in responses) == [200, 409]
    current = client.get("/api/projects/commerce-demo").json()
    assert current["revision"] == 2
    assert current["name"] in {"Editor one", "Editor two"}
    repeat = client.put("/api/projects/commerce-demo", json={"expected_revision": 1, "architecture": current["architecture"]})
    assert repeat.status_code == 200
    assert repeat.json()["revision"] == 2
    assert [row["revision"] for row in client.get("/api/projects/commerce-demo/versions").json()] == [2, 1]
    assert client.get("/api/projects/commerce-demo/versions/1").json()["architecture"] == original


def test_create_import_and_validate(client):
    graph = client.get("/api/templates").json()[0]["architecture"]
    assert len(client.get("/api/templates").json()) == 7
    created = client.post("/api/projects", json=graph)
    assert created.status_code == 201
    assert len(client.get("/api/projects").json()) == 2
    graph["edges"][0]["target"] = "unknown"
    assert client.post("/api/architecture/validate", json=graph).status_code == 422
    assert client.get("/api/projects/missing").status_code == 404


def test_graph_analysis_marks_dominators_and_async_semantics():
    graph = list_templates()[0]["architecture"].model_copy(deep=True)
    graph.nodes.append(graph.nodes[-1].model_copy(update={"id": "unused", "label": "Unused worker"}))
    actual = analyze(graph)
    assert actual["entries"] == ["clients"]
    assert actual["unreachable"] == ["unused"]
    assert "worker" not in actual["critical_path"]
    assert "postgres" in actual["critical_path"]
    assert [row["nodes"] for row in actual["findings"] if row["code"] == "single_point_of_failure"]
    graph.nodes[5].config.public = True
    graph.edges[0].config.tls = False
    assert {"missing_auth", "public_storage", "unencrypted_link"}.issubset({row["code"] for row in analyze(graph)["security"]})
    linked = graph.edges[0].model_copy(deep=True, update={"id": "feedback", "source": "gateway", "target": "clients"})
    linked.config.mode = "feedback"
    graph.edges.append(linked)
    assert not analyze(graph)["cycles"]
    linked.config.mode = "dependency"
    assert analyze(graph)["cycles"] == [["clients", "gateway"]]


@given(st.integers(min_value=1, max_value=100))
def test_linear_graph_critical_path_matches_independent_sum(count):
    graph = Architecture.model_validate({
        "nodes": [{"id": str(i), "type": "client" if i == 0 else "microservice", "label": str(i),
                   "config": {"latency_ms": i + 1}} for i in range(count)],
        "edges": [{"id": str(i), "source": str(i), "target": str(i + 1), "config": {"latency_ms": 2}} for i in range(count - 1)],
    })
    report = analyze(graph)
    assert report["critical_path"] == [str(i) for i in range(count)]
    assert report["critical_path_latency_ms"] == sum(range(1, count + 1)) + 2 * (count - 1)


def test_requirements_proposal_is_valid_repeatable_and_has_explicit_fallback(client):
    brief = {"name": "Banking API", "requirements": "Build a payments ledger with bank authentication.",
             "expected_rps": 200, "monthly_budget": 5, "availability_target": 0.999}
    response = client.post("/api/architect/propose", json=brief)
    assert response.status_code == 200
    plan = response.json()
    assert plan == client.post("/api/architect/propose", json=brief).json()
    assert plan["template"] == "Banking Transactions"
    assert plan["method"] == "rules-based"
    assert any("exceeds" in risk for risk in plan["risks"])
    assert client.post("/api/projects", json=plan["architecture"]).status_code == 201
