"""Durable snapshots for completed, project-associated simulations."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, select
from sqlalchemy.orm import Mapped, mapped_column

from .schema import Identifier
from .storage import Base, Project, iso, now, project_scope


class SimulationRun(Base):
    __tablename__ = "simulation_runs"
    __table_args__ = (Index("ix_simulation_runs_project_created_id", "project_id", "created_at", "id"),)

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    architecture_name: Mapped[str] = mapped_column(String(100))
    architecture: Mapped[dict] = mapped_column(JSON)
    config: Mapped[dict] = mapped_column(JSON)
    summary: Mapped[dict] = mapped_column(JSON)
    observations: Mapped[dict] = mapped_column(JSON)


def require_project(session, project_id, workspace_id):
    if session.scalar(select(Project.id).where(Project.id == project_id, project_scope(workspace_id))) is None:
        raise HTTPException(404, "Project not found")


def verify_project(sessions, project_id, workspace_id):
    with sessions() as session:
        require_project(session, project_id, workspace_id)


def record_run(sessions, project_id, run_id, graph, result):
    # Store summary and configuration separately so history pages never read the full graph or samples.
    observations = {key: value for key, value in result.items() if key not in ("config", "summary")}
    with sessions.begin() as session:
        session.add(SimulationRun(
            id=run_id, project_id=project_id, created_at=now(), architecture_name=graph.name,
            architecture=graph.model_dump(mode="json"), config=result["config"],
            summary=result["summary"], observations=observations,
        ))


router = APIRouter(prefix="/api/projects", tags=["simulation history"])


@router.get("/{project_id}/runs")
def project_runs(request: Request, project_id: Identifier,
                 limit: Annotated[int, Query(ge=1, le=100)] = 25,
                 offset: Annotated[int, Query(ge=0, le=2147483647)] = 0):
    with request.app.state.sessions() as session:
        require_project(session, project_id, request.state.access.workspace_id)
        rows = session.execute(select(
            SimulationRun.id, SimulationRun.project_id, SimulationRun.created_at, SimulationRun.architecture_name,
            SimulationRun.config, SimulationRun.summary,
        ).where(SimulationRun.project_id == project_id)
            .order_by(SimulationRun.created_at.desc(), SimulationRun.id.desc())
            .offset(offset).limit(limit)).mappings()
        return [{**row, "created_at": iso(row["created_at"])} for row in rows]


@router.get("/{project_id}/runs/{run_id}")
def project_run(request: Request, project_id: Identifier, run_id: Identifier):
    with request.app.state.sessions() as session:
        row = session.scalar(select(SimulationRun).join(Project).where(
            SimulationRun.id == run_id, SimulationRun.project_id == project_id,
            project_scope(request.state.access.workspace_id),
        ))
        if row is None:
            raise HTTPException(404, "Run not found in this project")
        result = {**row.observations, "summary": row.summary, "config": row.config}
        return {"id": row.id, "project_id": row.project_id, "created_at": iso(row.created_at),
                "architecture_name": row.architecture_name, "status": "completed", "progress": 1.0,
                "elapsed_s": result["elapsed_s"], "error": None, "result": result,
                "architecture": row.architecture, "config": row.config}
