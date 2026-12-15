"""Phase 5 what-if simulation of one process (ADR-017).

Every endpoint loads only the caller's organization's data (rule R3). Results
are ``AnalysisResult`` envelopes whose assumptions say they are estimates
(rule R6). Running a simulation never changes the process data.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from api.deps import OrgId, TenantSession
from api.routes.analytics import End, Start, _Context, _context, _with_period
from core.analysis_result import AnalysisResult
from core.simulation import (
    Scenario,
    ScenarioChange,
    SimulationModel,
    build_simulation_model,
    compare_scenarios,
    sensitivity_analysis,
)
from database import models as db

router = APIRouter(tags=["simulation"])

MAX_ATTRIBUTE_VALUES = 30

Replications = Annotated[int | None, Query(ge=5, le=200)]


class ScenarioIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    changes: list[ScenarioChange] = Field(min_length=1, max_length=20)
    replications: int | None = Field(None, ge=5, le=200)
    seed: int = Field(42, ge=0, le=2**31 - 1)


class CompareIn(BaseModel):
    scenarios: list[Scenario] = Field(min_length=1, max_length=4)
    replications: int | None = Field(None, ge=5, le=200)
    seed: int = Field(42, ge=0, le=2**31 - 1)


class SimulationOut(BaseModel):
    scenario_id: uuid.UUID
    result_id: uuid.UUID
    name: str
    changes: list[dict[str, Any]]
    created_at: datetime
    result: AnalysisResult


class PoolOut(BaseModel):
    activity: str
    partition_by: str | None
    partition: str
    capacity: int


class ModelOut(BaseModel):
    n_cases: int
    activities: list[str]
    resource_pools: list[PoolOut]
    segments: dict[str, list[str]]
    default_replications: int
    warnings: list[str]


def _settings(ctx: _Context) -> tuple[dict[str, str | None], int, float]:
    sim = ctx.config.simulation
    if sim is None:
        return {}, 30, 10.0
    parts = {p.activity: p.partition_by for p in sim.resource_pools}
    return parts, sim.replications, sim.baseline_tolerance_pct


def _model(ctx: _Context) -> SimulationModel:
    parts, _, _ = _settings(ctx)
    try:
        return build_simulation_model(ctx.events, ctx.attributes, parts)
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


def _compare(
    ctx: _Context, scenarios: list[Scenario], replications: int | None, seed: int
) -> AnalysisResult:
    _, default_reps, tolerance = _settings(ctx)
    try:
        return compare_scenarios(
            _model(ctx),
            scenarios,
            replications=replications or default_reps,
            seed=seed,
            kpis=ctx.config.kpis,
            tolerance_pct=tolerance,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


@router.get("/processes/{process_id}/simulation/model", response_model=ModelOut)
def simulation_model(
    process_id: uuid.UUID, org: OrgId, session: TenantSession, start: Start = None, end: End = None
) -> ModelOut:
    """What the baseline model learned: resource pools and capacities, segments."""
    ctx = _context(session, org, process_id, start, end)
    m = _model(ctx)
    _, reps, _ = _settings(ctx)
    segments: dict[str, set[str]] = {}
    for t in m.templates:
        for k, v in t.attributes.items():
            segments.setdefault(k, set()).add(v)
    return ModelOut(
        n_cases=m.n_cases,
        activities=sorted(m.activities),
        resource_pools=[
            PoolOut(
                activity=a,
                partition_by=m.pool_partition_by.get(a),
                partition=p,
                capacity=c,
            )
            for (a, p), c in sorted(m.pool_capacity.items())
        ],
        segments={
            k: sorted(v) for k, v in sorted(segments.items()) if len(v) <= MAX_ATTRIBUTE_VALUES
        },
        default_replications=reps,
        warnings=m.warnings,
    )


@router.get("/processes/{process_id}/simulations/sensitivity", response_model=AnalysisResult)
def sensitivity(
    process_id: uuid.UUID,
    org: OrgId,
    session: TenantSession,
    delta_pct: Annotated[float, Query(gt=0, lt=100)] = 20,
    replications: Replications = None,
    start: Start = None,
    end: End = None,
) -> AnalysisResult:
    ctx = _context(session, org, process_id, start, end)
    _, reps, _ = _settings(ctx)
    result = sensitivity_analysis(
        _model(ctx), delta=delta_pct / 100, replications=replications or reps
    )
    return _with_period(result, start, end)


@router.post("/processes/{process_id}/simulations/compare", response_model=AnalysisResult)
def compare(
    process_id: uuid.UUID,
    body: CompareIn,
    org: OrgId,
    session: TenantSession,
    start: Start = None,
    end: End = None,
) -> AnalysisResult:
    """Compare up to 4 scenarios with the baseline without saving them."""
    ctx = _context(session, org, process_id, start, end)
    return _with_period(_compare(ctx, body.scenarios, body.replications, body.seed), start, end)


def _out(sc: db.SimulationScenario, res: db.SimulationResult) -> SimulationOut:
    return SimulationOut(
        scenario_id=sc.id,
        result_id=res.id,
        name=sc.name,
        changes=sc.parameters.get("changes", []),
        created_at=res.created_at,
        result=AnalysisResult.model_validate(res.result_data),
    )


@router.post(
    "/processes/{process_id}/simulations",
    response_model=SimulationOut,
    status_code=status.HTTP_201_CREATED,
)
def create_simulation(
    process_id: uuid.UUID, body: ScenarioIn, org: OrgId, session: TenantSession
) -> SimulationOut:
    """Save a scenario and run it against the baseline (docs/Design.md API list)."""
    ctx = _context(session, org, process_id, None, None)
    scenario = Scenario(name=body.name, changes=body.changes)
    result = _compare(ctx, [scenario], body.replications, body.seed)
    validation = result.value["baseline_validation"]
    sc = db.SimulationScenario(
        organization_id=org,
        process_id=process_id,
        name=body.name,
        parameters={"changes": [c.model_dump(mode="json") for c in body.changes]},
    )
    session.add(sc)
    session.flush()
    res = db.SimulationResult(
        organization_id=org,
        scenario_id=sc.id,
        replications=result.value["replications"],
        seed=body.seed,
        baseline_error_pct=validation["error_pct"],
        within_tolerance=validation["within_tolerance"],
        result_data=result.model_dump(mode="json"),
    )
    session.add(res)
    session.flush()
    session.refresh(res)
    return _out(sc, res)


def _latest(session, org: uuid.UUID, process_id: uuid.UUID, scenario_id: uuid.UUID | None, limit):
    stmt = (
        select(db.SimulationScenario, db.SimulationResult)
        .join(db.SimulationResult, db.SimulationResult.scenario_id == db.SimulationScenario.id)
        .where(
            db.SimulationScenario.organization_id == org,
            db.SimulationResult.organization_id == org,
            db.SimulationScenario.process_id == process_id,
        )
        .order_by(db.SimulationResult.created_at.desc())
        .limit(limit)
    )
    if scenario_id:
        stmt = stmt.where(db.SimulationScenario.id == scenario_id)
    return session.execute(stmt).all()


@router.get("/processes/{process_id}/simulations", response_model=list[SimulationOut])
def list_simulations(
    process_id: uuid.UUID,
    org: OrgId,
    session: TenantSession,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[SimulationOut]:
    return [_out(sc, res) for sc, res in _latest(session, org, process_id, None, limit)]


@router.get("/processes/{process_id}/simulations/{scenario_id}", response_model=SimulationOut)
def get_simulation(
    process_id: uuid.UUID, scenario_id: uuid.UUID, org: OrgId, session: TenantSession
) -> SimulationOut:
    rows = _latest(session, org, process_id, scenario_id, 1)
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "simulation not found")
    return _out(*rows[0])
