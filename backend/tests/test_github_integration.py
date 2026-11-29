import base64
import hashlib
import json
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from archforge.app import create_app
from archforge.github_integration import FILE


class GitHub:
    """Exercises OAuth, selected installation reads, Git objects and PRs without network access."""

    def __init__(self):
        self.calls = []
        self.base = "a" * 40
        self.head = "b" * 40
        self.file = {"name": "Remote", "nodes": [], "edges": []}
        self.ref = None
        self.pr = None
        self.fail_after_pr = False
        self.verifier = None
        self.content = None

    def __call__(self, request):
        method, path = request.method, request.url.path
        self.calls.append((method, path))
        if request.url.host == "github.com":
            assert (method, path) == ("POST", "/login/oauth/access_token")
            data = parse_qs(request.content.decode())
            self.verifier = data["code_verifier"][0]
            assert data["client_secret"] == ["test-secret"] and data["code"] == ["test-code"]
            return httpx.Response(200, json={"access_token": "test-credential", "expires_in": 28800})
        assert request.url.host == "api.github.com"
        assert request.headers["Authorization"] == "Bearer test-credential"
        if path == "/user":
            return httpx.Response(200, json={"login": "ada"})
        if path == "/user/installations":
            return httpx.Response(200, json={"total_count": 1, "installations": [{"id": 4, "account": {"login": "org"}}]})
        if path == "/user/installations/4/repositories":
            return httpx.Response(200, json={"total_count": 1, "repositories": [
                {"id": 7, "full_name": "org/blueprints", "default_branch": "main", "private": True}]})
        prefix = "/repos/org/blueprints/"
        assert path.startswith(prefix)
        path = path[len(prefix):]
        body = json.loads(request.content) if request.content else None
        if path == "commits":
            return httpx.Response(200, json=[{"sha": self.base, "commit": {"message": "Add topology\n\nDetails",
                                  "author": {"name": "Ada", "date": "2026-01-01T06:00:00Z"}}}])
        if path == "branches/main":
            return httpx.Response(200, json={"commit": {"sha": self.base, "commit": {"tree": {"sha": "old-tree"}}}})
        if path == "contents/" + FILE:
            if self.file is None:
                return httpx.Response(404)
            raw = json.dumps(self.file).encode()
            return httpx.Response(200, json={"type": "file", "encoding": "base64", "size": len(raw),
                                  "content": base64.b64encode(raw).decode()})
        if path == "git/trees" and method == "POST":
            item, = body["tree"]
            assert item["path"] == FILE and body["base_tree"] == "old-tree" and item["mode"] == "100644"
            self.content = json.loads(item["content"])
            return httpx.Response(201, json={"sha": "new-tree"})
        if path == "git/commits" and method == "POST":
            assert body["parents"] == [self.base] and body["tree"] == "new-tree"
            return httpx.Response(201, json={"sha": self.head})
        if path.startswith("git/ref/heads/archforge/architecture-"):
            return httpx.Response(200, json={"object": {"sha": self.head}}) if self.ref else httpx.Response(404)
        if path == "git/refs" and method == "POST":
            assert body["ref"].startswith("refs/heads/archforge/architecture-") and body["sha"] == self.head
            self.ref = body["ref"]
            return httpx.Response(201, json={"ref": self.ref})
        if path == "pulls" and method == "GET":
            return httpx.Response(200, json=[self.pr] if self.pr else [])
        if path == "pulls" and method == "POST":
            assert self.ref == "refs/heads/" + body["head"] and body["base"] == "main"
            self.pr = {"number": 15, "head": {"sha": self.head, "repo": {"full_name": "org/blueprints"}}}
            if self.fail_after_pr:
                raise httpx.ReadError("response lost")
            return httpx.Response(201, json=self.pr)
        pytest.fail(f"Unexpected upstream request {method} {path}")

    @property
    def writes(self):
        return [path for method, path in self.calls if method == "POST" and path.startswith("/repos/")]


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("ARCHFORGE_AUTH_MODE", "accounts")
    monkeypatch.setenv("ARCHFORGE_COOKIE_SECURE", "0")
    monkeypatch.setenv("ARCHFORGE_GITHUB_CLIENT_ID", "test-client")
    monkeypatch.setenv("ARCHFORGE_GITHUB_CLIENT_SECRET", "test-secret")
    monkeypatch.setenv("ARCHFORGE_GITHUB_CALLBACK_URL", "http://localhost/api/github/callback")
    app = create_app("sqlite:///" + (tmp_path / "test.db").as_posix())
    upstream = GitHub()
    app.state.github_transport = httpx.MockTransport(upstream)
    with TestClient(app, follow_redirects=False, headers={"X-ArchForge-Request": "1"}) as client:
        register = client.post("/api/auth/register", json={"username": "reviewer", "password": "lengthy-example-password"})
        assert register.status_code == 201
        client.headers["X-ArchForge-Workspace"] = register.json()["workspace"]["id"]
        yield client, upstream


prefix = "/api/github/installations/4/repositories/7"
local = {"name": "Local proposal", "nodes": [], "edges": []}


def start(client):
    url = urlsplit(client.post("/api/github/authorize").json()["url"])
    assert url.netloc == "github.com" and url.path == "/login/oauth/authorize"
    return parse_qs(url.query)


def connect(client):
    query = start(client)
    response = client.get("/api/github/callback", params={"state": query["state"][0], "code": "test-code"})
    assert response.status_code == 303 and response.headers["location"] == "/github"
    return query


def test_session_bound_pkce_and_installation_reads(setup):
    client, github = setup
    state = connect(client)
    expected = base64.urlsafe_b64encode(hashlib.sha256(github.verifier.encode()).digest()).decode().rstrip("=")
    assert state["code_challenge"] == [expected] and state["code_challenge_method"] == ["S256"]
    assert client.get("/api/github/callback", params={"state": state["state"][0], "code": "test-code"}).status_code == 400
    assert client.get("/api/github/status").json()["login"] == "ada"
    assert client.get("/api/github/installations").json()["items"][0]["id"] == 4
    assert client.get("/api/github/installations/4/repositories").json()["items"][0]["name"] == "org/blueprints"
    assert client.get(prefix + "/commits").json()[0]["subject"] == "Add topology"
    assert client.get(prefix + "/architecture").json()["name"] == "Remote"
    assert client.get(prefix.replace("/7", "/99") + "/commits").status_code == 404
    github.file = {}
    assert client.get(prefix + "/architecture").status_code == 422
    github.file = None
    assert client.get(prefix + "/architecture").status_code == 404
    assert not github.writes
    assert client.delete("/api/github/connection").status_code == 200
    assert client.get("/api/github/installations").status_code == 401


def test_confirmation_pins_content_recovers_remote_pr_after_timeout(setup):
    client, github = setup
    connect(client)
    preview = client.post(prefix + "/preview", json=local)
    assert preview.status_code == 200
    plan = preview.json()
    assert plan["path"] == FILE and plan["before"]["name"] == "Remote"
    assert plan["branch"].startswith("archforge/architecture-")
    assert not github.writes
    for body in ({"preview_id": plan["id"]}, {"preview_id": plan["id"], "confirm": False},
                 {"preview_id": plan["id"], "confirm": True, "architecture": {}}):
        assert client.post("/api/github/publish", json=body).status_code == 422
    assert not github.writes
    github.fail_after_pr = True
    body = {"preview_id": plan["id"], "confirm": True}
    assert client.post("/api/github/publish", json=body).status_code == 502
    writes = list(github.writes)
    assert len(writes) == 4 and github.content["name"] == "Local proposal"
    for _ in range(2):
        result = client.post("/api/github/publish", json=body)
        assert result.status_code == 200 and result.json()["url"] == "https://github.com/org/blueprints/pull/15"
    assert github.writes == writes


def test_stale_preview_and_workspace_binding(setup):
    client, github = setup
    connect(client)
    preview = client.post(prefix + "/preview", json=local).json()
    github.base = "d" * 40
    assert client.post("/api/github/publish", json={"preview_id": preview["id"], "confirm": True}).status_code == 409
    assert not github.writes
    state = start(client)["state"][0]
    created = client.post("/api/workspaces", json={"name": "Another team"})
    assert created.status_code == 201
    client.headers["X-ArchForge-Workspace"] = created.json()["workspace"]["id"]
    assert client.get("/api/github/status").json()["connected"] is False
    assert client.get("/api/github/callback", params={"state": state, "code": "test-code"}).status_code == 400
    assert client.post("/api/github/publish", json={"preview_id": preview["id"], "confirm": True}).status_code == 401
    assert not github.writes

def test_missing_configuration_and_expired_preview(setup, monkeypatch):
    client, github = setup
    monkeypatch.delenv("ARCHFORGE_GITHUB_CLIENT_SECRET")
    assert client.get("/api/github/status").json()["configured"] is False
    assert client.post("/api/github/authorize").status_code == 503
    assert not github.calls
    monkeypatch.setenv("ARCHFORGE_GITHUB_CLIENT_SECRET", "test-secret")
    connect(client)
    unchanged = client.post(prefix + "/preview", json=github.file)
    assert unchanged.status_code == 409
    github.file = None
    plan = client.post(prefix + "/preview", json=local).json()
    assert plan["before"] is None
    next(iter(client.app.state.github_vault.connections.values())).plan.expires = 0
    assert client.post("/api/github/publish", json={"preview_id": plan["id"], "confirm": True}).status_code == 409
    assert not github.writes
