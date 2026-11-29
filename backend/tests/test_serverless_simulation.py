from fastapi.testclient import TestClient

from archforge import simulation_api
from archforge.app import create_app
from archforge.simulation import run_simulation

GRAPH = {"name": "Hosted run", "nodes": [{"id": "api", "type": "microservice", "label": "API"}]}
CONFIG = {"duration_s": 4, "arrival_rps": 10, "seed": 12}
HEADERS = {"X-ArchForge-Request": "1"}
PASSWORD = "a longer sample password"


def account(client, action, username):
    result = client.post("/api/auth/" + action, json={"username": username, "password": PASSWORD}, headers=HEADERS)
    assert result.is_success, result.text
    client.headers.update({**HEADERS, "X-ArchForge-Workspace": result.json()["workspace"]["id"]})


def test_inline_result_survives_instance_change_and_checks_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCHFORGE_SERVERLESS", "1")
    monkeypatch.setenv("ARCHFORGE_AUTH_MODE", "accounts")
    monkeypatch.setenv("ARCHFORGE_COOKIE_SECURE", "0")
    url = f"sqlite:///{(tmp_path / 'hosted.db').as_posix()}"
    with TestClient(create_app(url)) as client:
        account(client, "register", "reader1")
        project = client.post("/api/projects", json=GRAPH).json()["id"]
        response = client.post("/api/simulations", json={"architecture": GRAPH, "config": CONFIG, "project_id": project})
        assert response.status_code == 202
        run = response.json()
        assert run["status"] == "completed" and run["progress"] == 1 and run["error"] is None
        assert run["result"] == run_simulation(GRAPH, CONFIG)
        assert not client.app.state.simulation_jobs
    with TestClient(create_app(url)) as client:
        account(client, "login", "reader1")
        path = "/api/simulations/" + run["id"]
        assert client.get(path).json() == run
        assert client.get(f"/api/projects/{project}/runs").json()[0]["id"] == run["id"]
        for action in ("pause", "resume", "cancel"):
            assert client.post(path + "/" + action).status_code == 409
        account(client, "register", "reader2")
        assert client.get(path).status_code == 404
        assert client.post(path + "/cancel").status_code == 404
        assert client.post("/api/simulations", json={"architecture": GRAPH, "project_id": project}).status_code == 404


def test_inline_budgets_do_not_leave_partial_history(monkeypatch, tmp_path):
    monkeypatch.setenv("ARCHFORGE_SERVERLESS", "1")
    with TestClient(create_app(f"sqlite:///{(tmp_path / 'budget.db').as_posix()}")) as client:
        base = {"architecture": GRAPH, "project_id": "commerce-demo"}
        config = {"duration_s": 100, "arrival_pattern": "custom", "custom_rates": [{"time_s": 0, "rps": 201}]}
        assert client.post("/api/simulations", json={**base, "config": config}).status_code == 422
        monkeypatch.setattr(simulation_api, "FUNCTION_SECONDS", 0)
        timeout = client.post("/api/simulations", json={**base, "config": CONFIG})
        assert timeout.status_code == 422 and "time budget" in timeout.text
        monkeypatch.setattr(simulation_api, "FUNCTION_SECONDS", 30)
        monkeypatch.setattr(simulation_api, "FUNCTION_ATTEMPTS", 0)
        efforts = client.post("/api/simulations", json={**base, "config": CONFIG})
        assert efforts.status_code == 422 and "service attempts" in efforts.text
        assert client.get("/api/projects/commerce-demo/runs").json() == []
        monkeypatch.setattr(simulation_api, "FUNCTION_ATTEMPTS", 150000)
        transient = client.post("/api/simulations", json={"architecture": GRAPH, "config": CONFIG}).json()
        assert transient["status"] == "completed"
        assert client.get("/api/simulations/" + transient["id"]).status_code == 404
