from contextlib import contextmanager
from threading import BoundedSemaphore

from fastapi import APIRouter, HTTPException
from pydantic import Field

from .optimization import compare, optimize
from .schema import Architecture, Schema
from .simulation import SimulationConfig

router = APIRouter(prefix="/api", tags=["optimization"])
slots = BoundedSemaphore(2)


class OptimizationRequest(Schema):
    architecture: Architecture
    config: SimulationConfig = Field(default_factory=SimulationConfig)
    max_candidates: int = Field(default=4, ge=1, le=6)


class ComparisonRequest(Schema):
    baseline: Architecture
    candidate: Architecture
    config: SimulationConfig = Field(default_factory=SimulationConfig)


@contextmanager
def experiment_slot():
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "Two comparison or optimization experiments are already running")
    try:
        yield
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        slots.release()


@router.post("/optimize")
def optimize_architecture(request: OptimizationRequest):
    with experiment_slot():
        return optimize(request.architecture, request.config, request.max_candidates)


@router.post("/compare")
def compare_architectures(request: ComparisonRequest):
    with experiment_slot():
        return compare(request.baseline, request.candidate, request.config)
