"""In-process simulation jobs with REST controls and WebSocket progress snapshots."""

import asyncio
import logging
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from functools import partial
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import Field
from sqlalchemy.exc import SQLAlchemyError

from .accounts import resolve_access, trusted_origin
from .schema import Architecture, Identifier
from .simulation import Simulation, SimulationConfig, StrictModel
from .simulation_history import record_run, verify_project

log = logging.getLogger(__name__)
TERMINAL = {"completed", "cancelled", "failed"}
MAX_ACTIVE = 4
MAX_RETAINED = 32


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


def lookup(request, job_id):
    job = request.app.state.simulation_jobs.get(job_id)
    if job is None or job.workspace_id != job_workspace(request):
        raise HTTPException(status_code=404, detail="Simulation job was not found")
    return job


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
    jobs = http_request.app.state.simulation_jobs
    workspace_id = job_workspace(http_request)
    if request.project_id is not None:
        await asyncio.to_thread(verify_project, http_request.app.state.sessions, request.project_id, workspace_id)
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
    return lookup(request, job_id).snapshot()


@router.post("/{job_id}/pause")
async def pause_simulation(request: Request, job_id: str):
    job = lookup(request, job_id)
    async with job.work_lock:
        if job.status in TERMINAL:
            raise HTTPException(status_code=409, detail=f"Simulation is already {job.status}")
        job.status = "paused"
        job.notify()
    return job.snapshot()


@router.post("/{job_id}/resume")
async def resume_simulation(request: Request, job_id: str):
    job = lookup(request, job_id)
    if job.status in TERMINAL:
        raise HTTPException(status_code=409, detail=f"Simulation is already {job.status}")
    job.status = "running"
    job.notify()
    return job.snapshot()


@router.post("/{job_id}/cancel")
async def cancel_simulation(request: Request, job_id: str):
    job = lookup(request, job_id)
    async with job.work_lock:
        if job.status in TERMINAL and job.status != "cancelled":
            raise HTTPException(status_code=409, detail=f"Simulation is already {job.status}")
        job.status = "cancelled"
        job.notify()
    return job.snapshot()


@router.websocket("/{job_id}/ws")
async def simulation_stream(socket: WebSocket, job_id: str):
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
