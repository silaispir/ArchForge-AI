"""In-process simulation jobs with REST controls and WebSocket progress snapshots."""

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from functools import partial
from threading import BoundedSemaphore
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from .accounts import resolve_access, trusted_origin
from .schema import Architecture, Identifier
from .simulation import Simulation, SimulationConfig, StrictModel
from .simulation_history import SimulationRun, record_run, verify_project
from .storage import Project, project_scope

log = logging.getLogger(__name__)
TERMINAL = {"completed", "cancelled", "failed"}
MAX_ACTIVE = 4
MAX_RETAINED = 32
FUNCTION_ARRIVALS = 20_000
FUNCTION_ATTEMPTS = 150_000
FUNCTION_SECONDS = 30
function_slots = BoundedSemaphore(2)


class SimulationRequest(StrictModel):
    architecture: Architecture
    config: SimulationConfig = Field(default_factory=SimulationConfig)
    project_id: Identifier | None = None


@dataclass
class Job:
    duration: float
    result: dict
    workspace_id: str | None
    id: str = field(default_factory=lambda: uuid4().hex)
    status: str = "running"
    error: str | None = None
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    work_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    task: asyncio.Task | None = None

    def notify(self):
        signal, self.changed = self.changed, asyncio.Event()
        signal.set()

    def snapshot(self):
        elapsed = self.result["elapsed_s"]
        return {"id": self.id, "status": self.status, "progress": min(1, elapsed / self.duration),
                "elapsed_s": elapsed, "result": self.result, "error": self.error}


@asynccontextmanager
async def lifespan(app):
    jobs = app.state.simulation_jobs = {}
    if not hasattr(app.state, "auth_mode"):
        app.state.auth_mode = "local"
    yield
    tasks = []
    for job in list(jobs.values()):
        if job.task and not job.task.done():
            async with job.work_lock:
                if job.status not in TERMINAL:
                    job.status = "cancelled"
                    job.notify()
            tasks.append(job.task)
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
    jobs.clear()


router = APIRouter(prefix="/api/simulations", tags=["simulation"], lifespan=lifespan)


def job_workspace(request):
    return request.state.access.workspace_id if request.app.state.auth_mode == "accounts" else None


def archived_job(request, job_id):
    workspace_id = job_workspace(request)
    with request.app.state.sessions() as db:
        row = db.execute(select(SimulationRun.config, SimulationRun.summary, SimulationRun.observations)
                         .join(Project).where(SimulationRun.id == job_id, project_scope(workspace_id))).one_or_none()
    if row is None:
        raise HTTPException(404, "Simulation job was not found")
    result = {**row.observations, "config": row.config, "summary": row.summary}
    return Job(row.config["duration_s"], result, workspace_id, id=job_id, status="completed")


async def lookup(request, job_id):
    if os.getenv("ARCHFORGE_SERVERLESS") == "1":
        return await asyncio.to_thread(archived_job, request, job_id)
    job = request.app.state.simulation_jobs.get(job_id)
    if job is None or job.workspace_id != job_workspace(request):
        raise HTTPException(status_code=404, detail="Simulation job was not found")
    return job


def run_inline(request, sessions, workspace_id):
    expected = sum((end - start) * rate for start, end, rate in request.config.segments())
    if expected > FUNCTION_ARRIVALS:
        raise HTTPException(422, f"Hosted simulations support up to {FUNCTION_ARRIVALS} expected arrivals.")
    if not function_slots.acquire(blocking=False):
        raise HTTPException(429, "Two hosted simulations are already running.", headers={"Retry-After": "5"})
    try:
        deadline = time.monotonic() + FUNCTION_SECONDS
        engine = Simulation(request.architecture, request.config)
        while engine.env.now < engine.config.duration_s:
            engine.advance(max_events=512)
            if engine.work > FUNCTION_ATTEMPTS:
                raise HTTPException(422, f"Hosted simulation exceeded {FUNCTION_ATTEMPTS} service attempts.")
            if time.monotonic() >= deadline:
                raise HTTPException(422, "Hosted simulation exceeded its time budget. Reduce the workload.")
        result = engine.result()
        job = Job(engine.config.duration_s, result, workspace_id, status="completed")
        if request.project_id is not None:
            record_run(sessions, request.project_id, job.id, request.architecture, result)
        return job.snapshot()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except SQLAlchemyError as exc:
        log.exception("Could not archive hosted simulation")
        raise HTTPException(503, "The run finished, but its project history could not be saved.") from exc
    finally:
        function_slots.release()


def work_slice(engine, target_time):
    # A bounded wall-clock slice keeps pause and cancel responsive even with a large sample interval.
    deadline = time.monotonic() + 0.045
    while engine.env.now < target_time and time.monotonic() < deadline:
        engine.advance(max_events=2048)


async def drive(job, engine, archive=None):
    try:
        stride = min(job.duration, max(engine.config.sample_interval_s, job.duration / 35))
        next_publish = 0.0
        while job.status not in TERMINAL:
            if job.status == "paused":
                await job.changed.wait()
                continue
            async with job.work_lock:
                if job.status != "running":
                    continue
                await asyncio.to_thread(work_slice, engine, min(job.duration, engine.env.now + stride))
                if job.status in TERMINAL:
                    break
                ended = engine.env.now >= job.duration
                if ended or time.monotonic() >= next_publish:
                    result = await asyncio.to_thread(engine.result)
                    if job.status in TERMINAL:
                        break
                    job.result = result
                    if ended:
                        if archive is not None:
                            await asyncio.to_thread(archive, result)
                        job.status = "completed"
                    job.notify()
                    next_publish = time.monotonic() + 0.075
            if not ended:
                await asyncio.sleep(0.025)
    except Exception as exc:
        log.exception("Simulation %s stopped", job.id)
        job.status = "failed"
        if isinstance(exc, SQLAlchemyError):
            job.error = "The run finished, but its project history could not be saved"
        else:
            job.error = str(exc) if isinstance(exc, ValueError) else "The discrete-event job failed"
        job.notify()


@router.post("", status_code=202)
async def create_simulation(request: SimulationRequest, http_request: Request):
    workspace_id = job_workspace(http_request)
    if request.project_id is not None:
        await asyncio.to_thread(verify_project, http_request.app.state.sessions, request.project_id, workspace_id)
    if os.getenv("ARCHFORGE_SERVERLESS") == "1":
        return await asyncio.to_thread(run_inline, request, http_request.app.state.sessions, workspace_id)
    jobs = http_request.app.state.simulation_jobs
    if sum(job.status not in TERMINAL for job in jobs.values()) >= MAX_ACTIVE:
        raise HTTPException(status_code=429, detail="Four simulation jobs are already active")
    try:
        engine = Simulation(request.architecture, request.config)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if len(jobs) >= MAX_RETAINED:
        oldest = next((key for key, value in jobs.items() if value.status in TERMINAL), None)
        if oldest:
            del jobs[oldest]
    job = Job(engine.config.duration_s, engine.result(), workspace_id)
    jobs[job.id] = job
    archive = None
    if request.project_id is not None:
        archive = partial(record_run, http_request.app.state.sessions, request.project_id, job.id, request.architecture)
    job.task = asyncio.create_task(drive(job, engine, archive))
    return job.snapshot()


@router.get("/{job_id}")
async def simulation_status(request: Request, job_id: str):
    return (await lookup(request, job_id)).snapshot()


@router.post("/{job_id}/pause")
async def pause_simulation(request: Request, job_id: str):
    job = await lookup(request, job_id)
    async with job.work_lock:
        if job.status in TERMINAL:
            raise HTTPException(status_code=409, detail=f"Simulation is already {job.status}")
        job.status = "paused"
        job.notify()
    return job.snapshot()


@router.post("/{job_id}/resume")
async def resume_simulation(request: Request, job_id: str):
    job = await lookup(request, job_id)
    if job.status in TERMINAL:
        raise HTTPException(status_code=409, detail=f"Simulation is already {job.status}")
    job.status = "running"
    job.notify()
    return job.snapshot()


@router.post("/{job_id}/cancel")
async def cancel_simulation(request: Request, job_id: str):
    job = await lookup(request, job_id)
    async with job.work_lock:
        if job.status in TERMINAL and job.status != "cancelled":
            raise HTTPException(status_code=409, detail=f"Simulation is already {job.status}")
        job.status = "cancelled"
        job.notify()
    return job.snapshot()


@router.websocket("/{job_id}/ws")
async def simulation_stream(socket: WebSocket, job_id: str):
    if os.getenv("ARCHFORGE_SERVERLESS") == "1":
        await socket.close(code=1008, reason="Hosted runs return results in the HTTP response.")
        return
    if not trusted_origin(socket):
        await socket.close(code=1008)
        return
    job = socket.app.state.simulation_jobs.get(job_id)
    accounts = socket.app.state.auth_mode == "accounts"
    async def permitted():
        if job is None:
            return False
        if not accounts:
            return job.workspace_id is None
        access = await asyncio.to_thread(resolve_access, socket)
        return (access is not None and access.workspace_id == job.workspace_id
                and socket.query_params.get("workspace") == access.workspace_id)

    if accounts and not await permitted():
        await socket.close(code=1008)
        return
    await socket.accept()
    if job is None:
        await socket.close(code=1008, reason="Unknown simulation")
        return
    # Watch both directions so disconnects also release subscribers on a paused job.
    disconnect = asyncio.create_task(socket.receive())
    try:
        while True:
            if accounts and not await permitted():
                await socket.close(code=1008)
                return
            changed = job.changed
            snapshot = job.snapshot()
            await socket.send_json(snapshot)
            if snapshot["status"] in TERMINAL:
                await socket.close()
                return
            notified = asyncio.create_task(changed.wait())
            try:
                ready, _ = await asyncio.wait((disconnect, notified), timeout=5 if accounts else None,
                                              return_when=asyncio.FIRST_COMPLETED)
                if disconnect in ready:
                    if disconnect.result()["type"] == "websocket.disconnect":
                        return
                    disconnect = asyncio.create_task(socket.receive())
            finally:
                notified.cancel()
                await asyncio.gather(notified, return_exceptions=True)
    except WebSocketDisconnect:
        pass
    finally:
        disconnect.cancel()
        await asyncio.gather(disconnect, return_exceptions=True)
