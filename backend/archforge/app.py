import os
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .accounts import configure_access, router as accounts_router
from .analysis import analyze
from .architect import Brief, plan_architecture
from .generation import router as generation_router
from .github_integration import router as github_router
from .optimization_api import router as optimization_router
from .pricing import router as pricing_router
from .provider import provider_status
from .schema import Architecture, Identifier, Schema
from .simulation_api import router as simulation_router
from .simulation_history import router as history_router
from .storage import (Base, Project, Revision, RevisionConflict, create_project, database_url, iso,
                      make_database, project_payload, project_scope, read_project, save_project, seed_workspace)
from .templates import list_templates


class SaveGraph(Schema):
    architecture: Architecture
    expected_revision: int = Field(ge=1)


def get_session(request: Request):
    with request.app.state.sessions() as session:
        yield session


Db = Annotated[Session, Depends(get_session)]


def create_app(url: str | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI):
        engine, factory = make_database(url or database_url())
        application.state.sessions = factory
        if engine.dialect.name == "sqlite" and os.environ.get("ARCHFORGE_REQUIRE_MIGRATIONS") != "1":
            Base.metadata.create_all(engine)
        if application.state.auth_mode == "local":
            seed_workspace(factory, list_templates()[0]["architecture"])
        try:
            yield
        finally:
            engine.dispose()

    application = FastAPI(title="ArchForge AI", version="0.1.0", lifespan=lifespan,
                          docs_url="/api/docs", redoc_url="/api/redoc", openapi_url="/api/openapi.json")
    configure_access(application)
    application.include_router(accounts_router)
    application.include_router(simulation_router)
    application.include_router(history_router)
    application.include_router(optimization_router)
    application.include_router(generation_router)
    application.include_router(github_router)
    application.include_router(pricing_router)

    @application.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, error: RequestValidationError):
        # Validation responses should not echo passwords, model briefs, or OAuth query values.
        return JSONResponse(status_code=422, content={"detail": [
            {name: issue[name] for name in ("type", "loc", "msg")} for issue in error.errors()
        ]})

    @application.get("/api/health", tags=["system"])
    def health():
        return {"status": "ok", "version": application.version,
                "simulation_mode": "request" if os.getenv("ARCHFORGE_SERVERLESS") == "1" else "live"}

    @application.get("/api/templates", tags=["workspace"])
    def templates():
        return list_templates()

    @application.get("/api/projects", tags=["workspace"])
    def projects(request: Request, session: Db):
        return [project_payload(project) for project in session.scalars(
            select(Project).where(project_scope(request.state.access.workspace_id))
            .order_by(Project.updated_at.desc(), Project.id).limit(250)
        )]

    @application.post("/api/projects", status_code=201, tags=["workspace"])
    def new_project(architecture: Architecture, request: Request, session: Db):
        return create_project(session, architecture, workspace_id=request.state.access.workspace_id)

    @application.get("/api/projects/{project_id}", tags=["workspace"])
    def project(project_id: Identifier, request: Request, session: Db):
        result = read_project(session, project_id, request.state.access.workspace_id)
        if result is None:
            raise HTTPException(404, "Project not found.")
        return result

    @application.put("/api/projects/{project_id}", tags=["workspace"])
    def save(project_id: Identifier, body: SaveGraph, request: Request, session: Db):
        try:
            result = save_project(session, project_id, body.expected_revision, body.architecture,
                                  request.state.access.workspace_id)
        except RevisionConflict as exc:
            raise HTTPException(409, "This project has a newer revision. Reload or export your changes.") from exc
        if result is None:
            raise HTTPException(404, "Project not found.")
        return result

    @application.get("/api/projects/{project_id}/versions", tags=["workspace"])
    def versions(project_id: Identifier, request: Request, session: Db, limit: Annotated[int, Query(ge=1, le=100)] = 30):
        if session.scalar(select(Project.id).where(Project.id == project_id,
                          project_scope(request.state.access.workspace_id))) is None:
            raise HTTPException(404, "Project not found.")
        rows = session.scalars(select(Revision).where(Revision.project_id == project_id)
                               .order_by(Revision.revision.desc()).limit(limit))
        return [{"revision": row.revision, "created_at": iso(row.created_at)} for row in rows]

    @application.get("/api/projects/{project_id}/versions/{revision}", tags=["workspace"])
    def version(project_id: Identifier, revision: int, request: Request, session: Db):
        row = session.scalar(select(Revision).join(Project).where(Project.id == project_id,
                             Revision.revision == revision, project_scope(request.state.access.workspace_id)))
        if row is None:
            raise HTTPException(404, "Revision not found.")
        return {"revision": row.revision, "created_at": iso(row.created_at), "architecture": row.architecture}

    @application.post("/api/architecture/validate", tags=["architecture"])
    def validate(architecture: Architecture):
        return architecture

    @application.post("/api/architecture/analyze", tags=["architecture"])
    def analyze_architecture(architecture: Architecture):
        return analyze(architecture)

    @application.post("/api/architect/propose", tags=["architecture"])
    def propose(brief: Brief):
        return plan_architecture(brief)

    @application.get("/api/architect/provider", tags=["architecture"])
    def architect_provider():
        return provider_status()

    return application


app = create_app()
