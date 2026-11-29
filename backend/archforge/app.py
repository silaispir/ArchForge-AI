import os
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .analysis import analyze
from .architect import Brief, plan_architecture
from .generation import router as generation_router
from .optimization_api import router as optimization_router
from .schema import Architecture, Identifier, Schema
from .simulation_api import router as simulation_router
from .simulation_history import router as history_router
from .storage import (Base, Project, Revision, RevisionConflict, create_project, database_url, iso,
                      make_database, project_payload, read_project, save_project, seed_workspace)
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
        seed_workspace(factory, list_templates()[0]["architecture"])
        try:
            yield
        finally:
            engine.dispose()

    application = FastAPI(title="ArchForge AI", version="0.1.0", lifespan=lifespan,
                          docs_url="/api/docs", redoc_url="/api/redoc", openapi_url="/api/openapi.json")
    application.include_router(simulation_router)
    application.include_router(history_router)
    application.include_router(optimization_router)
    application.include_router(generation_router)

    @application.get("/api/health", tags=["system"])
    def health():
        return {"status": "ok", "version": application.version}

    @application.get("/api/templates", tags=["workspace"])
    def templates():
        return list_templates()

    @application.get("/api/projects", tags=["workspace"])
    def projects(session: Db):
        return [project_payload(project) for project in session.scalars(
            select(Project).order_by(Project.updated_at.desc(), Project.id).limit(250)
        )]

    @application.post("/api/projects", status_code=201, tags=["workspace"])
    def new_project(architecture: Architecture, session: Db):
        return create_project(session, architecture)

    @application.get("/api/projects/{project_id}", tags=["workspace"])
    def project(project_id: Identifier, session: Db):
        result = read_project(session, project_id)
        if result is None:
            raise HTTPException(404, "Project not found.")
        return result

    @application.put("/api/projects/{project_id}", tags=["workspace"])
    def save(project_id: Identifier, request: SaveGraph, session: Db):
        try:
            result = save_project(session, project_id, request.expected_revision, request.architecture)
        except RevisionConflict as exc:
            raise HTTPException(409, "This project has a newer revision. Reload or export your changes.") from exc
        if result is None:
            raise HTTPException(404, "Project not found.")
        return result

    @application.get("/api/projects/{project_id}/versions", tags=["workspace"])
    def versions(project_id: Identifier, session: Db, limit: Annotated[int, Query(ge=1, le=100)] = 30):
        if session.get(Project, project_id) is None:
            raise HTTPException(404, "Project not found.")
        rows = session.scalars(select(Revision).where(Revision.project_id == project_id)
                               .order_by(Revision.revision.desc()).limit(limit))
        return [{"revision": row.revision, "created_at": iso(row.created_at)} for row in rows]

    @application.get("/api/projects/{project_id}/versions/{revision}", tags=["workspace"])
    def version(project_id: Identifier, revision: int, session: Db):
        row = session.get(Revision, (project_id, revision))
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

    return application


app = create_app()
