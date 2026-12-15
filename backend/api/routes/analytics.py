"""Phase 3 analytics of one process: KPIs, bottlenecks, anomalies, conformance.

Every endpoint loads only the caller's organization's data (rule R3) and
returns ``AnalysisResult`` envelopes computed by pure ``core`` functions.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal

import pandas as pd
from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, ValidationError
from sqlalchemy import select

from api.deps import OrgId, TenantSession
from core.analysis_result import AnalysisResult
from core.analytics import calculate_kpi, filter_by_case_start, identify_bottlenecks
from core.anomaly_detection import detect_anomalies
from core.config import DomainConfig
from core.conformance import check_conformance
from database import models as db
from services import processes as svc
from services.event_log import load_case_attributes, load_event_log

router = APIRouter(tags=["analytics"])

Start = Annotated[datetime | None, Query(description="cases starting at or after (UTC if naive)")]
End = Annotated[datetime | None, Query(description="cases starting before (UTC if naive)")]


@dataclass
class _Context:
    config: DomainConfig
    events: pd.DataFrame
    attributes: pd.DataFrame


def _context(
    session, org: uuid.UUID, process_id: uuid.UUID, start: datetime | None, end: datetime | None
) -> _Context:
    try:
        process = svc.get_process(session, org, process_id)
    except svc.NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    try:
        config = DomainConfig.model_validate(process.configuration or {})
    except ValidationError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"process configuration is not valid: {exc.errors()[:3]}"
        ) from exc
    events = load_event_log(session, org, process_id)
    if events.empty:
        raise HTTPException(status.HTTP_409_CONFLICT, "no events imported for this process yet")
    events = filter_by_case_start(events, start, end)
    if events.empty:
        raise HTTPException(status.HTTP_409_CONFLICT, "no cases start in the selected period")
    return _Context(config, events, load_case_attributes(session, org, process_id))


def _with_period(result: AnalysisResult, start: datetime | None, end: datetime | None):
    if start or end:
        result.filters["case_start_from"] = start.isoformat() if start else None
        result.filters["case_start_before"] = end.isoformat() if end else None
    return result


@router.get("/processes/{process_id}/kpis", response_model=list[AnalysisResult])
def kpis(
    process_id: uuid.UUID,
    org: OrgId,
    session: TenantSession,
    group_by: str | None = None,
    trend: Literal["day", "week"] | None = None,
    start: Start = None,
    end: End = None,
) -> list[AnalysisResult]:
    ctx = _context(session, org, process_id, start, end)
    return [
        _with_period(
            calculate_kpi(
                ctx.events,
                k,
                case_attributes=ctx.attributes,
                group_by=group_by,
                trend=trend,
                timezone=ctx.config.process.source_timezone,
            ),
            start,
            end,
        )
        for k in ctx.config.kpis
    ]


@router.get("/processes/{process_id}/kpis/{kpi_id}", response_model=AnalysisResult)
def kpi(
    process_id: uuid.UUID,
    kpi_id: str,
    org: OrgId,
    session: TenantSession,
    group_by: str | None = None,
    trend: Literal["day", "week"] | None = None,
    start: Start = None,
    end: End = None,
) -> AnalysisResult:
    ctx = _context(session, org, process_id, start, end)
    definition = next((k for k in ctx.config.kpis if k.id == kpi_id), None)
    if definition is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown KPI {kpi_id!r}")
    result = calculate_kpi(
        ctx.events,
        definition,
        case_attributes=ctx.attributes,
        group_by=group_by,
        trend=trend,
        timezone=ctx.config.process.source_timezone,
    )
    return _with_period(result, start, end)


@router.get("/processes/{process_id}/bottlenecks", response_model=AnalysisResult)
def bottlenecks(
    process_id: uuid.UUID,
    org: OrgId,
    session: TenantSession,
    top_n: Annotated[int, Query(ge=1, le=50)] = 5,
    min_cases: Annotated[int | None, Query(ge=1)] = None,
    threshold_hours: Annotated[float | None, Query(ge=0)] = None,
    segment_by: str | None = None,
    min_ratio: Annotated[float, Query(ge=1.0)] = 2.0,
    start: Start = None,
    end: End = None,
) -> AnalysisResult:
    ctx = _context(session, org, process_id, start, end)
    result = identify_bottlenecks(
        ctx.events,
        top_n=top_n,
        min_cases=min_cases,
        threshold_hours=threshold_hours,
        case_attributes=ctx.attributes,
        segment_by=segment_by,
        min_ratio=min_ratio,
    )
    return _with_period(result, start, end)


@router.get("/processes/{process_id}/anomalies", response_model=AnalysisResult)
def anomalies(
    process_id: uuid.UUID,
    org: OrgId,
    session: TenantSession,
    method: Annotated[list[Literal["cycle_time_iqr", "loops"]] | None, Query()] = None,
    k: Annotated[float, Query(gt=0, le=10)] = 1.5,
    start: Start = None,
    end: End = None,
) -> AnalysisResult:
    ctx = _context(session, org, process_id, start, end)
    methods = method or ["cycle_time_iqr", "loops"]
    return _with_period(detect_anomalies(ctx.events, methods=methods, k=k), start, end)


@router.get("/processes/{process_id}/conformance", response_model=AnalysisResult)
def conformance(
    process_id: uuid.UUID,
    org: OrgId,
    session: TenantSession,
    rule_id: Annotated[list[str] | None, Query()] = None,
    start: Start = None,
    end: End = None,
) -> AnalysisResult:
    ctx = _context(session, org, process_id, start, end)
    result = check_conformance(
        ctx.events,
        ctx.config.business_rules,
        ctx.config.reference_model,
        rule_ids=rule_id,
    )
    return _with_period(result, start, end)


class CaseEvent(BaseModel):
    activity: str
    timestamp: datetime
    event_end_time: datetime | None
    resource: str | None


class CaseDetail(BaseModel):
    case_id: str
    attributes: dict
    events: list[CaseEvent]


@router.get("/processes/{process_id}/cases/{case_id}", response_model=CaseDetail)
def case_detail(
    process_id: uuid.UUID, case_id: str, org: OrgId, session: TenantSession
) -> CaseDetail:
    """One case's timeline, for drilling into the evidence of any result."""
    case = session.scalar(
        select(db.Case).where(
            db.Case.organization_id == org,
            db.Case.process_id == process_id,
            db.Case.external_case_id == case_id,
        )
    )
    if case is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "case not found")
    rows = session.execute(
        select(
            db.Activity.normalized_name,
            db.Event.timestamp,
            db.Event.event_end_time,
            db.Event.attributes["resource"].astext,
        )
        .join(db.Activity, db.Activity.id == db.Event.activity_id)
        .where(db.Event.organization_id == org, db.Event.case_id == case.id)
        .order_by(db.Event.timestamp, db.Event.source_record_id)
    ).all()
    return CaseDetail(
        case_id=case.external_case_id,
        attributes=case.attributes or {},
        events=[
            CaseEvent(activity=a, timestamp=t, event_end_time=e, resource=r) for a, t, e, r in rows
        ],
    )
