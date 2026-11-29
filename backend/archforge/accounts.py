"""Cookie sessions, workspace membership, and shared HTTP/WebSocket access checks."""

import asyncio
import hashlib
import hmac
import os
import re
import secrets
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from threading import BoundedSemaphore, Lock
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field, SecretStr, StringConstraints
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, mapped_column
from starlette.requests import HTTPConnection

from .schema import Schema
from .storage import Base, add_project, now
from .templates import list_templates


COOKIE = "archforge_session"
SESSION_SECONDS = 7 * 24 * 60 * 60
Role = Literal["owner", "member", "viewer"]
Username = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=3, max_length=40,
                                            pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")]
WorkspaceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))


class Membership(Base):
    __tablename__ = "workspace_members"
    __table_args__ = (CheckConstraint("role IN ('owner', 'member', 'viewer')", name="ck_workspace_members_role"),)

    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(10))


class LoginSession(Base):
    __tablename__ = "login_sessions"

    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


@dataclass(frozen=True)
class Access:
    user_id: str | None = None
    workspace_id: str | None = None
    role: str = "owner"
    session_id: str | None = None


def digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def resolve_access(conn: HTTPConnection) -> Access | None:
    if conn.app.state.auth_mode == "local":
        return Access()
    token = conn.cookies.get(COOKIE, "")
    if not re.fullmatch("[A-Za-z0-9_-]{43}", token):
        return None
    with conn.app.state.sessions() as db:
        row = db.execute(select(LoginSession.user_id, LoginSession.workspace_id, Membership.role,
                                LoginSession.digest).join(Membership, (
            (LoginSession.user_id == Membership.user_id) & (LoginSession.workspace_id == Membership.workspace_id)
        )).where(LoginSession.digest == digest(token), LoginSession.expires_at > now())).one_or_none()
        return Access(*row) if row else None


def trusted_origin(conn: HTTPConnection):
    source = conn.headers.get("origin")
    if source is None:
        return True  # Non-browser clients still need the mutation header in account mode.
    scheme = {"ws": "http", "wss": "https"}.get(conn.url.scheme, conn.url.scheme)
    expected = getattr(conn.app.state, "public_origin", "") or f"{scheme}://{conn.url.netloc}"
    return source == expected


class AttemptLimiter:
    """Bounded, per-process throttle shared by registration and password verification."""

    def __init__(self):
        self.buckets = OrderedDict()
        self.lock = Lock()

    def check(self, key, limit):
        current = time.monotonic()
        with self.lock:
            bucket = self.buckets.setdefault(key, deque())
            self.buckets.move_to_end(key)
            while bucket and bucket[0] <= current - 300:
                bucket.popleft()
            if len(bucket) >= limit:
                raise HTTPException(429, "Too many attempts. Try again in five minutes.",
                                    headers={"Retry-After": "300"})
            bucket.append(current)
            if len(self.buckets) > 4096:
                self.buckets.popitem(last=False)


def configure_access(app):
    mode = os.getenv("ARCHFORGE_AUTH_MODE", "local")
    if mode not in ("local", "accounts"):
        raise ValueError("ARCHFORGE_AUTH_MODE must be local or accounts")
    origin = os.getenv("ARCHFORGE_PUBLIC_ORIGIN", "").rstrip("/")
    if origin:
        parsed = urlsplit(origin)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username
                or parsed.password or parsed.path or parsed.query or parsed.fragment):
            raise ValueError("ARCHFORGE_PUBLIC_ORIGIN must be an HTTP(S) origin")
    app.state.auth_mode = mode
    app.state.public_origin = origin
    secure = os.getenv("ARCHFORGE_COOKIE_SECURE", "1")
    if secure not in ("0", "1"):
        raise ValueError("ARCHFORGE_COOKIE_SECURE must be 0 or 1")
    app.state.cookie_secure = secure == "1"
    app.state.attempts = AttemptLimiter()

    @app.middleware("http")
    async def check_access(request: Request, call_next):
        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)
        try:
            write = request.method not in ("GET", "HEAD", "OPTIONS")
            if write and not trusted_origin(request):
                raise HTTPException(403, "Request origin is not allowed.")
            if mode == "accounts" and write and request.headers.get("x-archforge-request") != "1":
                raise HTTPException(403, "Missing same-origin request header.")
            access = await asyncio.to_thread(resolve_access, request) if mode == "accounts" else Access()
            request.state.access = access
            public = path in ("/api/auth/session", "/api/auth/register", "/api/auth/login", "/api/health")
            if mode == "accounts" and not public:
                if access is None:
                    raise HTTPException(401, "Sign in to access this workspace.")
                if path not in ("/api/auth/logout", "/api/github/callback", "/api/docs", "/api/redoc",
                                "/api/openapi.json"):
                    if request.headers.get("x-archforge-workspace") != access.workspace_id:
                        raise HTTPException(409, "Your active workspace changed. Reload to continue.")
                self_service = (path in ("/api/workspaces", "/api/github/authorize", "/api/github/connection")
                                or re.fullmatch(r"/api/workspaces/[^/]+/select", path))
                if (write and access.role == "viewer" and not self_service and path not in (
                        "/api/auth/logout", "/api/architecture/analyze", "/api/architecture/validate",
                        "/api/pricing/compare", "/api/generation/preview", "/api/generation/archive",
                        "/api/optimize", "/api/compare")):
                    raise HTTPException(403, "A workspace member or owner is required.")
            response = await call_next(request)
        except HTTPException as exc:
            response = JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)
        if mode == "accounts":
            response.headers["Cache-Control"] = "no-store"
        return response


def account_mode(request):
    if request.app.state.auth_mode != "accounts":
        raise HTTPException(404, "Accounts are disabled in local mode.")


def session_payload(db, access: Access | None, mode="accounts"):
    payload = {"mode": mode, "user": None, "workspace": None, "workspaces": []}
    if access is None or access.user_id is None:
        return payload
    user = db.get(User, access.user_id)
    spaces = [dict(row) for row in db.execute(select(Workspace.id, Workspace.name, Membership.role)
              .join(Membership).where(Membership.user_id == access.user_id)
              .order_by(Workspace.name, Workspace.id)).mappings()]
    return {**payload, "user": {"id": user.id, "username": user.username}, "workspaces": spaces,
            "workspace": next((space for space in spaces if space["id"] == access.workspace_id), None)}


def new_workspace(db, user_id, name):
    workspace = Workspace(id=str(uuid4()), name=name)
    db.add(workspace)
    db.flush()
    db.add(Membership(user_id=user_id, workspace_id=workspace.id, role="owner"))
    add_project(db, list_templates()[0]["architecture"], workspace_id=workspace.id)
    return workspace.id


def issue_session(db, request, response, user_id, workspace_id, role):
    token = secrets.token_urlsafe(32)
    key = digest(token)
    db.execute(delete(LoginSession).where(LoginSession.expires_at <= now()))
    previous = request.cookies.get(COOKIE)
    if previous:
        db.execute(delete(LoginSession).where(LoginSession.digest == digest(previous)))
    db.add(LoginSession(digest=key, user_id=user_id, workspace_id=workspace_id,
                        expires_at=now() + timedelta(seconds=SESSION_SECONDS)))
    response.set_cookie(COOKIE, token, httponly=True, secure=request.app.state.cookie_secure, samesite="lax",
                        path="/api", max_age=SESSION_SECONDS)
    return session_payload(db, Access(user_id, workspace_id, role, key))


hash_slots = BoundedSemaphore(4)


def password_key(password, salt):
    if not hash_slots.acquire(blocking=False):
        raise HTTPException(429, "Password verification is busy. Try again shortly.")
    try:
        return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**15, r=8, p=3, maxmem=64*1024*1024).hex()
    finally:
        hash_slots.release()


class Credentials(Schema):
    username: Username
    password: SecretStr = Field(min_length=12, max_length=128)


class CreateWorkspace(Schema):
    name: WorkspaceName


class SetMember(Schema):
    username: Username
    role: Literal["member", "viewer"]


router = APIRouter(prefix="/api", tags=["accounts"])


@router.get("/auth/session")
def current_session(request: Request):
    with request.app.state.sessions() as db:
        return session_payload(db, request.state.access, request.app.state.auth_mode)


def throttle(request, username):
    limiter = request.app.state.attempts
    limiter.check(("ip", request.client.host if request.client else "unknown"), 30)
    limiter.check(("username", username), 10)


@router.post("/auth/register", status_code=201)
def register(body: Credentials, request: Request, response: Response):
    account_mode(request)
    throttle(request, body.username)
    salt = secrets.token_bytes(16)
    hashed = "s1:" + salt.hex() + ":" + password_key(body.password.get_secret_value(), salt)
    with request.app.state.sessions.begin() as db:
        user = User(id=str(uuid4()), username=body.username, password_hash=hashed)
        db.add(user)
        try:
            db.flush()
        except IntegrityError as exc:
            raise HTTPException(409, "Username is unavailable.") from exc
        workspace_id = new_workspace(db, user.id, f"{user.username}'s workspace")
        return issue_session(db, request, response, user.id, workspace_id, "owner")


@router.post("/auth/login")
def login(body: Credentials, request: Request, response: Response):
    account_mode(request)
    throttle(request, body.username)
    with request.app.state.sessions.begin() as db:
        user = db.scalar(select(User).where(User.username == body.username))
        # Perform equivalent key derivation for unknown usernames.
        salt, expected = user.password_hash.split(":")[1:] if user else ("00"*16, "00"*64)
        matches = hmac.compare_digest(password_key(body.password.get_secret_value(), bytes.fromhex(salt)), expected)
        if not matches or user is None:
            raise HTTPException(401, "Invalid username or password.")
        member = db.scalars(select(Membership).where(Membership.user_id == user.id, Membership.role == "owner")
                            .order_by(Membership.workspace_id)).first()
        return issue_session(db, request, response, user.id, member.workspace_id, member.role)


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    account_mode(request)
    with request.app.state.sessions.begin() as db:
        db.execute(delete(LoginSession).where(LoginSession.digest == request.state.access.session_id))
    response.delete_cookie(COOKIE, path="/api", secure=request.app.state.cookie_secure,
                           httponly=True, samesite="lax")
    return {"ok": True}


@router.post("/workspaces", status_code=201)
def create_workspace(body: CreateWorkspace, request: Request):
    account_mode(request)
    access = request.state.access
    with request.app.state.sessions.begin() as db:
        workspace_id = new_workspace(db, access.user_id, body.name)
        db.execute(update(LoginSession).where(LoginSession.digest == access.session_id).values(workspace_id=workspace_id))
        return session_payload(db, Access(access.user_id, workspace_id, "owner", access.session_id))


@router.post("/workspaces/{workspace_id}/select")
def select_workspace(workspace_id: str, request: Request):
    account_mode(request)
    access = request.state.access
    with request.app.state.sessions.begin() as db:
        member = db.get(Membership, (workspace_id, access.user_id))
        if member is None:
            raise HTTPException(404, "Workspace not found.")
        db.execute(update(LoginSession).where(LoginSession.digest == access.session_id).values(workspace_id=workspace_id))
        return session_payload(db, Access(access.user_id, workspace_id, member.role, access.session_id))


def manage_members(request, workspace_id):
    account_mode(request)
    access = request.state.access
    if access.workspace_id != workspace_id:
        raise HTTPException(404, "Workspace not found.")
    if access.role != "owner":
        raise HTTPException(403, "Only the workspace owner can manage members.")


@router.get("/workspaces/{workspace_id}/members")
def members(workspace_id: str, request: Request):
    manage_members(request, workspace_id)
    with request.app.state.sessions() as db:
        return [dict(row) for row in db.execute(select(User.id, User.username, Membership.role)
                .join(Membership).where(Membership.workspace_id == workspace_id)
                .order_by(User.username)).mappings()]


@router.put("/workspaces/{workspace_id}/members")
def set_member(body: SetMember, workspace_id: str, request: Request):
    manage_members(request, workspace_id)
    with request.app.state.sessions.begin() as db:
        user = db.scalar(select(User).where(User.username == body.username))
        if user is None:
            raise HTTPException(404, "No account has that username.")
        row = db.get(Membership, (workspace_id, user.id))
        if row is None:
            db.add(Membership(user_id=user.id, workspace_id=workspace_id, role=body.role))
        elif row.role == "owner":
            raise HTTPException(409, "The owner role is permanent.")
        else:
            row.role = body.role
        try:
            db.flush()
        except IntegrityError as exc:
            raise HTTPException(409, "Membership changed. Refresh and try again.") from exc
        return {"id": user.id, "username": user.username, "role": body.role}


@router.delete("/workspaces/{workspace_id}/members/{user_id}")
def remove_member(workspace_id: str, user_id: str, request: Request):
    manage_members(request, workspace_id)
    with request.app.state.sessions.begin() as db:
        row = db.get(Membership, (workspace_id, user_id))
        if row is None:
            raise HTTPException(404, "Member not found.")
        if row.role == "owner":
            raise HTTPException(409, "The owner role is permanent.")
        personal = db.scalar(select(Membership.workspace_id).where(Membership.user_id == user_id,
                             Membership.role == "owner").order_by(Membership.workspace_id).limit(1))
        db.execute(update(LoginSession).where(LoginSession.user_id == user_id,
                   LoginSession.workspace_id == workspace_id).values(workspace_id=personal))
        db.delete(row)
        return {"ok": True}
