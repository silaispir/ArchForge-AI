"""GitHub App user authorization and reviewed, single-file repository exports."""
import base64
import binascii
import hashlib
import json
import os
import re
import secrets
import time
from dataclasses import dataclass
from typing import Annotated, Literal
from urllib.parse import quote, urlencode, urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import Field, ValidationError

from .schema import Architecture, Schema

router = APIRouter(prefix="/api/github", tags=["github"])
FILE = "archforge/architecture.json"
MAX_FILE = 1_000_000
PAGE_SIZE = 20
Scope = tuple[str, str, str]
Page = Annotated[int, Query(ge=1, le=100_000)]


@dataclass
class Flow:
    state: str
    verifier: str
    expires: float
    consumed: bool = False


@dataclass
class Plan:
    id: str
    expires: float
    installation: int
    repository: int
    page: int
    full_name: str
    base: str
    base_sha: str
    tree: str
    branch: str
    content: str
    head: str | None = None
    number: int | None = None
    running: bool = False


@dataclass
class Connection:
    token: str
    expires: float
    login: str
    plan: Plan | None = None


class Vault:
    def __init__(self):
        self.flows: dict[Scope, Flow] = {}
        self.connections: dict[Scope, Connection] = {}


def vault(request: Request) -> Vault:
    if not hasattr(request.app.state, "github_vault"):
        request.app.state.github_vault = Vault()
    store = request.app.state.github_vault
    now = time.monotonic()
    for collection in (store.connections, store.flows):
        for key in [key for key, entry in collection.items() if entry.expires <= now]:
            del collection[key]
    return store


def settings():
    client = os.getenv("ARCHFORGE_GITHUB_CLIENT_ID", "").strip()
    secret = os.getenv("ARCHFORGE_GITHUB_CLIENT_SECRET", "").strip()
    callback = os.getenv("ARCHFORGE_GITHUB_CALLBACK_URL", "").strip()
    try:
        url = urlsplit(callback)
        allowed_origin = bool(url.hostname) and (url.scheme == "https" or (
            url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}))
        if (client and secret and allowed_origin and url.path == "/api/github/callback"
                and not (url.username or url.password or url.query or url.fragment)):
            return {"client_id": client, "client_secret": secret, "redirect_uri": callback}
    except ValueError:
        pass
    return None


def scope(request: Request) -> Scope:
    access = request.state.access
    if not (access.user_id and access.workspace_id and access.session_id):
        raise HTTPException(401, "Sign in to connect a GitHub account.")
    return access.user_id, access.workspace_id, access.session_id


def connection(request: Request):
    result = vault(request).connections.get(scope(request))
    if not result:
        raise HTTPException(401, "Connect your GitHub account to continue.")
    return result


def require_writer(request: Request):
    if request.state.access.role not in {"member", "owner"}:
        raise HTTPException(403, "An editing role is required to export an architecture.")


def client(request: Request):
    return httpx.AsyncClient(transport=getattr(request.app.state, "github_transport", None),
                             timeout=15, follow_redirects=False, trust_env=False)


async def upstream(http, method, url, *, token=None, missing=False, **kwargs):
    headers = {"Accept": "application/json"}
    if token:
        headers.update({"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                        "X-GitHub-Api-Version": "2026-03-10"})
    try:
        async with http.stream(method, url, headers=headers, **kwargs) as result:
            status = result.status_code
            if status == 404 and missing:
                return None
            if not 200 <= status < 300:
                detail = {
                    401: "GitHub authorization expired. Reconnect your account.",
                    403: "GitHub denied this action. Check app permissions or rate limits.",
                    404: "The GitHub resource is unavailable to this connection.",
                    409: "The GitHub repository state changed or the repository is empty.",
                    422: "GitHub could not apply this change. Check branch rules and repository permissions.",
                    429: "GitHub rate limit reached. Try again later.",
                }
                raise HTTPException(status if status in detail else 502, detail.get(status, "GitHub is unavailable."))
            body = bytearray()
            async for chunk in result.aiter_bytes():
                body.extend(chunk)
                if len(body) > 3_000_000:
                    raise HTTPException(413, "GitHub response exceeds the supported size.")
            return json.loads(body)
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "GitHub could not be reached or returned an invalid response.") from exc


def api(http, conn, method, path, **kwargs):
    return upstream(http, method, "https://api.github.com" + path, token=conn.token, **kwargs)


@router.get("/status")
async def get_status(request: Request):
    access = request.state.access
    current = vault(request).connections.get((access.user_id, access.workspace_id, access.session_id))
    slug = os.getenv("ARCHFORGE_GITHUB_APP_SLUG", "")
    return {"configured": settings() is not None, "authenticated": bool(access.user_id),
            "connected": current is not None, "login": current.login if current else None,
            "can_export": bool(access.user_id) and access.role in {"member", "owner"},
            "install_url": "https://github.com/apps/" + slug + "/installations/new"
            if re.fullmatch(r"[a-zA-Z0-9-]{1,100}", slug) else None}


@router.post("/authorize")
async def authorize(request: Request):
    key = scope(request)
    config = settings()
    if not config:
        raise HTTPException(503, "The GitHub App is not configured.")
    store = vault(request)
    if key not in store.flows and len(store.flows) + len(store.connections) >= 512:
        raise HTTPException(503, "GitHub connection capacity reached. Try again later.")
    flow = Flow(secrets.token_urlsafe(32), secrets.token_urlsafe(64), time.monotonic() + 600)
    store.flows[key] = flow
    digest = hashlib.sha256(flow.verifier.encode()).digest()
    params = {"client_id": config["client_id"], "redirect_uri": config["redirect_uri"], "state": flow.state,
              "code_challenge_method": "S256", "code_challenge": base64.urlsafe_b64encode(digest).decode().rstrip("=")}
    return {"url": "https://github.com/login/oauth/authorize?" + urlencode(params)}


@router.get("/callback")
async def callback(request: Request, state: Annotated[str, Query(max_length=128)],
                   code: Annotated[str, Query(max_length=512)] = ""):
    key = scope(request)
    store = vault(request)
    flow = store.flows.get(key)
    if not flow or flow.consumed or not secrets.compare_digest(flow.state.encode(), state.encode()):
        raise HTTPException(400, "This GitHub authorization request expired or belongs to another session.")
    flow.consumed = True
    redirect_headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    config = settings()
    if not config or not code:
        del store.flows[key]
        return RedirectResponse("/github?connection=cancelled", status_code=303, headers=redirect_headers)
    try:
        async with client(request) as http:
            data = await upstream(http, "POST", "https://github.com/login/oauth/access_token",
                                  data={**config, "code": code, "code_verifier": flow.verifier})
            ttl = min(int(data.get("expires_in", 28800)), 28800)
            if not isinstance(data.get("access_token"), str) or not data["access_token"] or ttl <= 0:
                raise ValueError
            conn = Connection(data["access_token"], time.monotonic() + ttl, "")
            user = await api(http, conn, "GET", "/user")
            conn.login = user["login"]
            if store.flows.get(key) is not flow or flow.expires <= time.monotonic():
                raise ValueError
            store.connections[key] = conn
    except (HTTPException, ValueError, TypeError, KeyError, AttributeError):
        return RedirectResponse("/github?connection=failed", status_code=303, headers=redirect_headers)
    finally:
        if store.flows.get(key) is flow:
            del store.flows[key]
    return RedirectResponse("/github", status_code=303, headers=redirect_headers)


@router.delete("/connection")
async def disconnect(request: Request):
    key = scope(request)
    store = vault(request)
    store.flows.pop(key, None)
    store.connections.pop(key, None)
    return {"connected": False}


@router.get("/installations")
async def installations(request: Request, page: Page = 1):
    conn = connection(request)
    async with client(request) as http:
        data = await api(http, conn, "GET", "/user/installations", params={"per_page": PAGE_SIZE, "page": page})
    return {"items": [{"id": item["id"], "name": item["account"]["login"]} for item in data["installations"]],
            "has_more": page * PAGE_SIZE < data["total_count"]}


async def repo_page(http, conn, installation, page):
    data = await api(http, conn, "GET", f"/user/installations/{installation}/repositories",
                     params={"per_page": PAGE_SIZE, "page": page})
    return {"items": [{"id": repo["id"], "name": repo["full_name"], "branch": repo["default_branch"],
                       "private": repo["private"]} for repo in data["repositories"]],
            "has_more": page * PAGE_SIZE < data["total_count"]}


@router.get("/installations/{installation}/repositories")
async def repositories(request: Request, installation: int, page: Page = 1):
    conn = connection(request)
    async with client(request) as http:
        return await repo_page(http, conn, installation, page)


async def selected(http, conn, installation, repository, page):
    items = await repo_page(http, conn, installation, page)
    for item in items["items"]:
        if (item["id"] == repository and re.fullmatch(r"[\w.-]+/[\w.-]+", item["name"], re.ASCII)
                and all(part not in {".", ".."} for part in item["name"].split("/"))):
            return item
    raise HTTPException(404, "The selected repository is no longer on this installation page. Refresh the list.")


REPO = "/installations/{installation}/repositories/{repository}"


@router.get(REPO + "/commits")
async def commits(request: Request, installation: int, repository: int, page: Page = 1):
    conn = connection(request)
    async with client(request) as http:
        repo = await selected(http, conn, installation, repository, page)
        rows = await api(http, conn, "GET", "/repos/" + repo["name"] + "/commits",
                         params={"per_page": 12, "sha": repo["branch"]})
    return [{"sha": row["sha"], "subject": row["commit"]["message"].split("\n", 1)[0][:220],
             "author": row["commit"]["author"]["name"], "date": row["commit"]["author"]["date"]} for row in rows]


async def architecture_file(http, conn, name, ref):
    file = await api(http, conn, "GET", f"/repos/{name}/contents/{FILE}", params={"ref": ref}, missing=True)
    if file is None:
        return None
    if not isinstance(file, dict) or file.get("type") != "file":
        raise HTTPException(422, "The repository architecture path must be a JSON file.")
    if file.get("size", MAX_FILE + 1) > MAX_FILE or file.get("encoding") != "base64":
        raise HTTPException(413, "The repository architecture file exceeds the supported size.")
    try:
        raw = base64.b64decode("".join(file["content"].split()), validate=True)
        graph = json.loads(raw)
        if len(raw) > MAX_FILE or not isinstance(graph, dict) or not {"nodes", "edges"} <= graph.keys():
            raise ValueError
        return Architecture.model_validate(graph)
    except (ValueError, binascii.Error, ValidationError, RecursionError) as exc:
        raise HTTPException(422, "The repository file is not a valid ArchForge architecture.") from exc


@router.get(REPO + "/architecture")
async def import_graph(request: Request, installation: int, repository: int, page: Page = 1):
    conn = connection(request)
    async with client(request) as http:
        repo = await selected(http, conn, installation, repository, page)
        graph = await architecture_file(http, conn, repo["name"], repo["branch"])
    if graph is None:
        raise HTTPException(404, FILE + " was not found on the default branch.")
    return graph


def graph_summary(graph):
    return {"name": graph.name, "nodes": len(graph.nodes), "edges": len(graph.edges)} if graph else None


@router.post(REPO + "/preview")
async def preview(request: Request, installation: int, repository: int, architecture: Architecture, page: Page = 1):
    conn = connection(request)
    require_writer(request)
    content = architecture.model_dump_json(indent=2) + "\n"
    if len(content.encode()) > MAX_FILE:
        raise HTTPException(413, "Architecture exceeds the supported export size.")
    async with client(request) as http:
        repo = await selected(http, conn, installation, repository, page)
        name, base = repo["name"], repo["branch"]
        branch = await api(http, conn, "GET", f"/repos/{name}/branches/" + quote(base, safe=""))
        sha = branch["commit"]["sha"]
        before = await architecture_file(http, conn, name, sha)
    if before == architecture:
        raise HTTPException(409, "This architecture already matches the default branch.")
    plan = Plan(secrets.token_urlsafe(32), time.monotonic() + 600, installation, repository, page, name, base,
                sha, branch["commit"]["commit"]["tree"]["sha"], "archforge/architecture-" + secrets.token_hex(5), content)
    conn.plan = plan
    return {"id": plan.id, "repository": name, "branch": plan.branch, "base": base, "base_sha": sha, "path": FILE,
            "before": graph_summary(before), "after": graph_summary(architecture), "architecture": architecture}


class Confirmation(Schema):
    preview_id: str = Field(min_length=32, max_length=100)
    confirm: Literal[True]


async def publish(http, conn, plan):
    repo = await selected(http, conn, plan.installation, plan.repository, plan.page)
    if (repo["name"], repo["branch"]) != (plan.full_name, plan.base):
        raise HTTPException(409, "The repository or default branch changed. Review a new preview.")
    prefix = "/repos/" + plan.full_name
    if plan.number:
        return plan.number
    # Publish a fully formed commit through a new ref. The base branch is never updated.
    if not plan.head:
        base = await api(http, conn, "GET", prefix + "/branches/" + quote(plan.base, safe=""))
        if base["commit"]["sha"] != plan.base_sha:
            raise HTTPException(409, "The default branch advanced. Review a new preview.")
        tree = await api(http, conn, "POST", prefix + "/git/trees", json={"base_tree": plan.tree,
                         "tree": [{"path": FILE, "mode": "100644", "type": "blob", "content": plan.content}]})
        commit = await api(http, conn, "POST", prefix + "/git/commits", json={
            "message": "Update ArchForge architecture", "tree": tree["sha"], "parents": [plan.base_sha]})
        plan.head = commit["sha"]
    # Recover a previously accepted ref or PR when the upstream response was lost.
    ref = await api(http, conn, "GET", prefix + "/git/ref/heads/" + plan.branch, missing=True)
    if ref is None:
        await api(http, conn, "POST", prefix + "/git/refs", json={"ref": "refs/heads/" + plan.branch, "sha": plan.head})
    elif not isinstance(ref, dict) or ref["object"]["sha"] != plan.head:
        raise HTTPException(409, "The export branch changed. Review a new preview.")
    pulls = await api(http, conn, "GET", prefix + "/pulls", params={
        "state": "all", "base": plan.base, "head": plan.full_name.split("/")[0] + ":" + plan.branch})
    for pull in pulls:
        if pull["head"]["sha"] == plan.head and pull["head"]["repo"]["full_name"] == plan.full_name:
            return int(pull["number"])
    result = await api(http, conn, "POST", prefix + "/pulls", json={"title": "Update ArchForge architecture",
                       "base": plan.base, "head": plan.branch, "body": "Update `" + FILE + "` from ArchForge AI."})
    return int(result["number"])


@router.post("/publish")
async def confirm_export(request: Request, body: Confirmation):
    conn = connection(request)
    require_writer(request)
    plan = conn.plan
    if not plan or not secrets.compare_digest(plan.id.encode(), body.preview_id.encode()) or plan.expires <= time.monotonic():
        raise HTTPException(409, "The export preview expired. Review a new preview.")
    if plan.running:
        raise HTTPException(409, "This export is already running.")
    plan.running = True
    try:
        async with client(request) as http:
            plan.number = await publish(http, conn, plan)
    finally:
        plan.running = False
    return {"number": plan.number, "url": f"https://github.com/{plan.full_name}/pull/{plan.number}"}
