from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from archforge.app import create_app
from archforge.storage import make_database


GRAPH = {"name": "Archived design", "nodes": [{"id": "api", "type": "microservice", "label": "API"}]}
CONFIG = {"duration_s": 2, "sample_interval_s": 0.25, "arrival_rps": 8, "seed": 31}


def finish(client, payload):
    response = client.post("/api/simulations", json=payload)
    assert response.status_code == 202
    run_id = response.json()["id"]
    with client.websocket_connect(f"/api/simulations/{run_id}/ws") as stream:
        while True:
            snapshot = stream.receive_json()
            assert snapshot["status"] != "failed", snapshot
            if snapshot["status"] == "completed":
                return snapshot


def test_project_run_survives_restart_with_graph_and_metrics(tmp_path):
    url = f"sqlite:///{(tmp_path / 'history.db').as_posix()}"
    with TestClient(create_app(url)) as client:
        project = client.post("/api/projects", json=GRAPH).json()["id"]
        assert client.get(f"/api/projects/{project}/runs").json() == []
        payload = {"project_id": project, "architecture": GRAPH, "config": CONFIG}
        first = finish(client, payload)
        second = finish(client, {**payload, "config": {**CONFIG, "seed": 32}})
        history = client.get(f"/api/projects/{project}/runs").json()
        assert [row["id"] for row in history] == [second["id"], first["id"]]
        assert history[1]["summary"] == first["result"]["summary"]
        assert history[1]["created_at"] and "architecture" not in history[1]
        changed = client.put(f"/api/projects/{project}", json={
            "architecture": {**GRAPH, "name": "Revised after simulation"}, "expected_revision": 1,
        })
        assert changed.status_code == 200
    with TestClient(create_app(url)) as client:
        assert client.get("/api/simulations/" + first["id"]).status_code == 404
        page = client.get(f"/api/projects/{project}/runs?limit=1&offset=1").json()
        assert [row["id"] for row in page] == [first["id"]]
        archived = client.get(f"/api/projects/{project}/runs/{first['id']}").json()
        assert archived["result"] == first["result"]
        assert archived["status"] == "completed" and archived["progress"] == 1
        assert archived["architecture"]["name"] == GRAPH["name"]
        assert archived["config"]["seed"] == CONFIG["seed"]
        assert client.get(f"/api/projects/commerce-demo/runs/{first['id']}").status_code == 404
        assert client.get(f"/api/projects/{project}/runs?limit=101").status_code == 422


def test_history_excludes_unassociated_cancelled_and_unknown_projects(tmp_path):
    url = f"sqlite:///{(tmp_path / 'filter.db').as_posix()}"
    with TestClient(create_app(url)) as client:
        payload = {"architecture": GRAPH, "config": CONFIG}
        assert client.post("/api/simulations", json={**payload, "project_id": "unknown"}).status_code == 404
        assert client.get("/api/projects/unknown/runs").status_code == 404
        finish(client, payload)
        active = client.post("/api/simulations", json={
            **payload, "config": {**CONFIG, "duration_s": 60}, "project_id": "commerce-demo",
        }).json()["id"]
        assert client.post(f"/api/simulations/{active}/cancel").json()["status"] == "cancelled"
        assert client.get("/api/projects/commerce-demo/runs").json() == []
        assert client.get(f"/api/projects/commerce-demo/runs/{active}").status_code == 404


def test_upgrade_preserves_prior_schema_and_registers_history(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'migrated.db').as_posix()}"
    monkeypatch.setenv("ARCHFORGE_DATABASE_URL", url)
    migration_config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(migration_config, "0001")
    engine, _ = make_database(url)
    try:
        assert "simulation_runs" not in inspect(engine).get_table_names()
        command.upgrade(migration_config, "head")
        assert "simulation_runs" in inspect(engine).get_table_names()
        command.check(migration_config)
        monkeypatch.setenv("ARCHFORGE_REQUIRE_MIGRATIONS", "1")
        with TestClient(create_app(url)) as client:
            payload = {"architecture": GRAPH, "config": CONFIG, "project_id": "commerce-demo"}
            archived_id = finish(client, payload)["id"]
            assert client.get("/api/projects/commerce-demo/runs").json()[0]["id"] == archived_id
    finally:
        engine.dispose()
