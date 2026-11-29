import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from archforge.accounts import COOKIE, LoginSession, User
from archforge.app import create_app


HEADERS = {"X-ArchForge-Request": "1"}
PASSWORD = "correct horse battery staple"
GRAPH = {"name": "Private graph", "nodes": [{"id": "api", "type": "microservice", "label": "API"}]}
CONFIG = {"duration_s": 5, "arrival_rps": 8, "sample_interval_s": 0.25}


@pytest.fixture
def instance(monkeypatch, tmp_path):
    monkeypatch.setenv("ARCHFORGE_AUTH_MODE", "accounts")
    monkeypatch.setenv("ARCHFORGE_COOKIE_SECURE", "0")
    with TestClient(create_app(f"sqlite:///{(tmp_path / 'accounts.db').as_posix()}")) as client:
        yield client


def register(client, username):
    response = client.post("/api/auth/register", headers=HEADERS, json={"username": username, "password": PASSWORD})
    assert response.status_code == 201, response.text
    return response.json()


def active(client, space):
    client.headers.update({**HEADERS, "X-ArchForge-Workspace": space["id"]})


def sign_in(client, username):
    response = client.post("/api/auth/login", headers=HEADERS, json={"username": username, "password": PASSWORD})
    assert response.status_code == 200
    active(client, response.json()["workspace"])
    return response.json()


def test_cookie_login_revocation_and_origin(instance):
    client = instance
    assert client.get("/api/auth/session").json()["user"] is None
    assert client.get("/api/projects").status_code == 401
    assert client.get("/api/templates").status_code == 401
    creds = {"username": "Alice", "password": PASSWORD}
    assert client.post("/api/auth/register", json=creds).status_code == 403
    assert client.post("/api/auth/register", headers={**HEADERS, "Origin": "https://elsewhere.example"},
                       json=creds).status_code == 403
    response = client.post("/api/auth/register", headers={**HEADERS, "Origin": "http://testserver"}, json=creds)
    assert response.status_code == 201, response.text
    assert "HttpOnly" in response.headers["set-cookie"] and "SameSite=lax" in response.headers["set-cookie"]
    assert response.json()["user"]["username"] == "alice"
    assert client.get("/api/auth/session").json() == response.json()
    token = client.cookies.get(COOKIE)
    with client.app.state.sessions() as db:
        assert db.scalar(select(LoginSession.digest)) != token
        assert PASSWORD not in db.scalar(select(User.password_hash))
    assert client.get("/api/projects").status_code == 409  # An unpinned request cannot use the active workspace.
    active(client, response.json()["workspace"])
    assert client.post("/api/projects", json=GRAPH).status_code == 201
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/projects", headers={"Cookie": f"{COOKIE}={token}"}).status_code == 401
    assert client.post("/api/auth/login", json={**creds, "password": "another password"}).status_code == 401
    assert sign_in(client, "Alice")["workspace"] == response.json()["workspace"]
    assert token != client.cookies.get(COOKIE)


def test_rate_limits_login(instance):
    for i in range(10):
        assert instance.post("/api/auth/login", headers=HEADERS, json={
            "username": "absent", "password": PASSWORD,
        }).status_code == 401
    blocked = instance.post("/api/auth/login", headers=HEADERS, json={"username": "absent", "password": PASSWORD})
    assert blocked.status_code == 429 and blocked.headers.get("Retry-After")


def test_legacy_and_private_projects_stay_separate(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'preserve.db').as_posix()}"
    with TestClient(create_app(url)) as local:
        legacy = local.post("/api/projects", json=GRAPH).json()
    monkeypatch.setenv("ARCHFORGE_AUTH_MODE", "accounts")
    monkeypatch.setenv("ARCHFORGE_COOKIE_SECURE", "0")
    with TestClient(create_app(url)) as client:
        account = register(client, "alice")
        active(client, account["workspace"])
        for project_id in ("commerce-demo", legacy["id"]):
            for suffix in ("", "/versions", "/versions/1", "/runs", "/runs/missing"):
                assert client.get(f"/api/projects/{project_id}{suffix}").status_code == 404
        private = client.post("/api/projects", json=legacy["architecture"]).json()
    monkeypatch.setenv("ARCHFORGE_AUTH_MODE", "local")
    with TestClient(create_app(url)) as local:
        assert local.get("/api/projects/" + legacy["id"]).json() == legacy
        assert local.get("/api/projects/" + private["id"]).status_code == 404
        assert private["id"] not in {r["id"] for r in local.get("/api/projects").json()}


def test_memberships_and_active_sockets(instance):
    client = instance
    bob = register(client, "bob")
    alice = register(client, "alice")
    space = alice["workspace"]
    active(client, space)
    project = client.post("/api/projects", json=GRAPH).json()["id"]
    payload = {"architecture": GRAPH, "config": CONFIG, "project_id": project}
    job = client.post("/api/simulations", json=payload).json()["id"]
    base = f"/api/simulations/{job}"
    with client.websocket_connect(f"{base}/ws?workspace={space['id']}") as stream:
        while True:
            snapshot = stream.receive_json()
            if snapshot["status"] == "completed":
                break
    members = f"/api/workspaces/{space['id']}/members"
    assert client.put(members, json={"username": "bob", "role": "viewer"}).status_code == 200
    assert client.put(members, json={"username": "alice", "role": "viewer"}).status_code == 409
    sign_in(client, "bob")
    for suffix in ("", "/versions", "/versions/1", "/runs", f"/runs/{job}"):
        assert client.get(f"/api/projects/{project}{suffix}").status_code == 404
    assert client.post("/api/simulations", json=payload).status_code == 404
    assert client.get(base).status_code == 404
    assert client.post(base + "/cancel").status_code == 404
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"{base}/ws?workspace={space['id']}"):
            pass
    selection = client.post(f"/api/workspaces/{space['id']}/select")
    assert selection.json()["workspace"]["role"] == "viewer"
    assert client.get(f"/api/projects/{project}").status_code == 409
    active(client, space)
    assert client.get(f"/api/projects/{project}/runs/{job}").status_code == 200
    assert client.post("/api/simulations", json=payload).status_code == 403
    assert client.put(f"/api/projects/{project}", json={"expected_revision": 1, "architecture": GRAPH}).status_code == 403
    assert client.get(members).status_code == 403
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"{base}/ws?workspace={space['id']}", headers={"Origin": "https://other.example"}):
            pass
    bob_cookie = client.cookies.get(COOKIE)
    # A different browser session manages membership while Bob retains his original cookie.
    client.cookies.clear()
    sign_in(client, "alice")
    long_job = client.post("/api/simulations", json={**payload, "config": {**CONFIG, "duration_s": 240}}).json()["id"]
    long_base = f"/api/simulations/{long_job}"
    assert client.post(long_base + "/pause").json()["status"] == "paused"
    with client.websocket_connect(f"{long_base}/ws?workspace={space['id']}",
                                  headers={"Cookie": f"{COOKIE}={bob_cookie}"}) as stream:
        assert stream.receive_json()["status"] == "paused"
        assert client.delete(members + "/" + bob["user"]["id"]).status_code == 200
        client.post(long_base + "/resume")
        with pytest.raises(WebSocketDisconnect):
            stream.receive_json()
    assert client.get(base, headers={"Cookie": f"{COOKIE}={bob_cookie}"}).status_code == 409
    assert client.get(members).json() == [{**alice["user"], "role": "owner"}]


def test_workspace_switch_and_member_edits(instance):
    client = instance
    bob = register(client, "bob")
    alice = register(client, "alice")
    a = alice["workspace"]
    active(client, a)
    personal_project = client.get("/api/projects").json()[0]["id"]
    shared = client.post("/api/workspaces", json={"name": "  Team space  "}).json()["workspace"]
    assert shared["name"] == "Team space"
    assert client.post("/api/projects", json=GRAPH).status_code == 409
    active(client, shared)
    assert client.get("/api/projects/" + personal_project).status_code == 404
    members = "/api/workspaces/" + shared["id"] + "/members"
    assert client.put(members, json={"username": "bob", "role": "member"}).status_code == 200
    sign_in(client, "bob")
    assert client.post("/api/workspaces/" + a["id"] + "/select").status_code == 404
    assert client.post("/api/workspaces/" + shared["id"] + "/select").json()["workspace"]["role"] == "member"
    active(client, shared)
    assert client.post("/api/projects", json=GRAPH).status_code == 201
    assert client.put(members, json={"username": "bob", "role": "viewer"}).status_code == 403
    assert client.post("/api/workspaces/" + bob["workspace"]["id"] + "/select").status_code == 200
