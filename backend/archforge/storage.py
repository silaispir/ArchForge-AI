import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, URL, create_engine, event, select, update
from sqlalchemy.pool import NullPool
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .schema import Architecture


def now() -> datetime:
    return datetime.now(timezone.utc)


def database_url() -> str | URL:
    configured = os.environ.get("ARCHFORGE_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if configured:
        if configured.startswith(("postgres://", "postgresql://")):
            configured = "postgresql+psycopg://" + configured.split("://", 1)[1]
        return configured
    host = os.environ.get("ARCHFORGE_DATABASE_HOST")
    if host:
        return URL.create(
            "postgresql+psycopg",
            username=os.environ.get("ARCHFORGE_DATABASE_USER", "archforge"),
            password=os.environ.get("ARCHFORGE_DATABASE_PASSWORD"),
            host=host,
            port=int(os.environ.get("ARCHFORGE_DATABASE_PORT", "5432")),
            database=os.environ.get("ARCHFORGE_DATABASE_NAME", "archforge"),
        )
    if os.environ.get("ARCHFORGE_SERVERLESS") == "1":
        raise RuntimeError("Connect a PostgreSQL database before starting the hosted workspace.")
    directory = Path.cwd() / ".archforge"
    directory.mkdir(exist_ok=True)
    return f"sqlite:///{(directory / 'workspace.db').as_posix()}"


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    revision: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Revision(Base):
    __tablename__ = "architecture_revisions"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    architecture: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WorkspaceProject(Base):
    __tablename__ = "workspace_projects"

    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="RESTRICT"), index=True)


def project_scope(workspace_id: str | None):
    mapping = select(WorkspaceProject.project_id).where(WorkspaceProject.project_id == Project.id)
    if workspace_id is None:
        return ~mapping.exists()
    return mapping.where(WorkspaceProject.workspace_id == workspace_id).exists()


def make_database(url: str | URL):
    options = {"poolclass": NullPool} if os.environ.get("ARCHFORGE_SERVERLESS") == "1" else {}
    engine = create_engine(url, pool_pre_ping=True, **options)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return engine, sessionmaker(engine, expire_on_commit=False)


def add_project(session: Session, architecture: Architecture, project_id: str | None = None,
                workspace_id: str | None = None) -> dict:
    timestamp = now()
    project = Project(id=project_id or str(uuid4()), name=architecture.name, revision=1, updated_at=timestamp)
    snapshot = Revision(project_id=project.id, revision=1, architecture=architecture.model_dump(mode="json"),
                        created_at=timestamp)
    session.add(project)
    session.flush()
    session.add(snapshot)
    if workspace_id is not None:
        session.add(WorkspaceProject(project_id=project.id, workspace_id=workspace_id))
    return project_payload(project, snapshot)


def create_project(session: Session, architecture: Architecture, project_id: str | None = None,
                   workspace_id: str | None = None) -> dict:
    with session.begin():
        return add_project(session, architecture, project_id, workspace_id)


def seed_workspace(factory, architecture: Architecture):
    with factory() as session:
        if session.get(Project, "commerce-demo") is not None:
            return
    with factory() as session:
        try:
            create_project(session, architecture, "commerce-demo")
        except IntegrityError:
            if session.get(Project, "commerce-demo") is None:
                raise


def iso(timestamp: datetime) -> str:
    return timestamp.replace(tzinfo=timestamp.tzinfo or timezone.utc).isoformat()


def project_payload(project: Project, snapshot: Revision | None = None) -> dict:
    payload = {"id": project.id, "name": project.name, "revision": project.revision,
               "updated_at": iso(project.updated_at)}
    if snapshot is not None:
        payload["architecture"] = snapshot.architecture
    return payload


def read_project(session: Session, project_id: str, workspace_id: str | None = None) -> dict | None:
    row = session.execute(
        select(Project, Revision).join(
            Revision, (Revision.project_id == Project.id) & (Revision.revision == Project.revision)
        ).where(Project.id == project_id, project_scope(workspace_id))
    ).one_or_none()
    return project_payload(*row) if row else None


class RevisionConflict(Exception):
    pass


def save_project(session: Session, project_id: str, expected_revision: int, architecture: Architecture,
                 workspace_id: str | None = None) -> dict | None:
    current = read_project(session, project_id, workspace_id)
    if current is None:
        return None
    graph = architecture.model_dump(mode="json")
    if current["architecture"] == graph:
        return current
    if current["revision"] != expected_revision:
        raise RevisionConflict
    timestamp = now()
    next_revision = expected_revision + 1
    updated = session.execute(update(Project).where(
        Project.id == project_id, Project.revision == expected_revision, project_scope(workspace_id)
    ).values(name=architecture.name, revision=next_revision, updated_at=timestamp))
    if updated.rowcount != 1:
        raise RevisionConflict
    session.add(Revision(project_id=project_id, revision=next_revision, architecture=graph, created_at=timestamp))
    session.commit()
    return {"id": project_id, "name": architecture.name, "revision": next_revision,
            "updated_at": iso(timestamp), "architecture": graph}
