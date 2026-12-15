"""Processes, CSV imports and process-mining views of one process."""

from __future__ import annotations

import json
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from api.deps import AppSettings, OrgId, TenantSession
from api.schemas import ActivityOut, ImportJobOut, ProcessCreate, ProcessOut, TemplateOut
from core.analysis_result import AnalysisResult
from core.config import DomainConfig, FieldMappingConfig
from core.process_discovery import analyze_variants, discover_dfg, discover_inductive_model
from database import models as db
from services import processes as svc
from services.event_log import load_event_log
from services.imports import ImportFailed, run_import

router = APIRouter(tags=["processes"])


def _not_found(exc: Exception) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


def _process_out(session, process: db.Process, with_counts: bool = False) -> ProcessOut:
    cfg = process.configuration or {}
    out = ProcessOut.model_validate(process)
    out.domain = cfg.get("domain")
    out.field_mapping = cfg.get("field_mapping")
    out.case_attributes = [a["name"] for a in cfg.get("case_attributes", [])]
    labels = {a["name"]: a for a in cfg.get("activities", [])}
    names = session.scalars(
        select(db.Activity.normalized_name)
        .where(db.Activity.process_id == process.id)
        .order_by(db.Activity.normalized_name)
    ).all()
    out.activities = [
        ActivityOut(
            name=n,
            label=labels.get(n, {}).get("label_th"),
            aliases=labels.get(n, {}).get("aliases", []),
        )
        for n in names
    ]
    if with_counts:
        out.event_count = session.scalar(
            select(func.count())
            .select_from(db.Event)
            .where(
                db.Event.organization_id == process.organization_id,
                db.Event.process_id == process.id,
            )
        )
        out.case_count = session.scalar(
            select(func.count())
            .select_from(db.Case)
            .where(
                db.Case.organization_id == process.organization_id, db.Case.process_id == process.id
            )
        )
    return out


@router.get("/domain-templates", response_model=list[TemplateOut])
def list_templates(settings: AppSettings) -> list[dict[str, str]]:
    return svc.list_templates(settings.domain_config_dir)


@router.get("/processes", response_model=list[ProcessOut])
def list_processes(org: OrgId, session: TenantSession) -> list[ProcessOut]:
    return [_process_out(session, p, with_counts=True) for p in svc.list_processes(session, org)]


@router.post("/processes", response_model=ProcessOut, status_code=201)
def create_process(
    body: ProcessCreate, org: OrgId, session: TenantSession, settings: AppSettings
) -> ProcessOut:
    try:
        if body.template_id:
            config = svc.load_template(settings.domain_config_dir, body.template_id)
        else:
            config = DomainConfig.model_validate(body.configuration)
    except svc.NotFoundError as exc:
        raise _not_found(exc) from exc
    except ValidationError as exc:
        raise HTTPException(422, json.loads(exc.json())) from exc
    try:
        with session.begin_nested():
            process = svc.create_process(session, org, config, body.name)
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "a process with this name exists") from exc
    return _process_out(session, process)


@router.get("/processes/{process_id}", response_model=ProcessOut)
def get_process(process_id: uuid.UUID, org: OrgId, session: TenantSession) -> ProcessOut:
    try:
        process = svc.get_process(session, org, process_id)
    except svc.NotFoundError as exc:
        raise _not_found(exc) from exc
    return _process_out(session, process, with_counts=True)


def _parse_json_form(raw: str | None, name: str) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(422, f"{name} is not valid JSON") from exc


@router.post("/processes/{process_id}/imports", response_model=ImportJobOut, status_code=201)
async def create_import(
    process_id: uuid.UUID,
    org: OrgId,
    session: TenantSession,
    settings: AppSettings,
    file: Annotated[UploadFile, File(description="CSV event log")],
    field_mapping: Annotated[str | None, Form(description="JSON FieldMappingConfig")] = None,
    activity_mapping: Annotated[
        str | None, Form(description='JSON {"raw name": "normalized name"}')
    ] = None,
) -> db.ImportJob:
    try:
        process = svc.get_process(session, org, process_id)
    except svc.NotFoundError as exc:
        raise _not_found(exc) from exc

    mapping_json = _parse_json_form(field_mapping, "field_mapping")
    try:
        mapping = FieldMappingConfig.model_validate(mapping_json) if mapping_json else None
    except ValidationError as exc:
        raise HTTPException(422, json.loads(exc.json())) from exc
    overrides = _parse_json_form(activity_mapping, "activity_mapping") or {}
    if not isinstance(overrides, dict) or not all(
        isinstance(k, str) and isinstance(v, str) and v.strip() for k, v in overrides.items()
    ):
        raise HTTPException(422, "activity_mapping must map strings to non-empty strings")

    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "file too large")

    try:
        with session.begin_nested():
            return run_import(session, org, process, data, file.filename, mapping, overrides)
    except ImportFailed as exc:
        # Rolled back to the savepoint; keep a record of the failed attempt.
        failed = db.ImportJob(
            organization_id=org,
            process_id=process.id,
            source_filename=exc.job.source_filename,
            status="failed",
            configuration=exc.job.configuration,
            data_quality_summary=exc.job.data_quality_summary,
            error_message=str(exc),
            rows_total=exc.job.rows_total,
            finished_at=exc.job.finished_at,
        )
        session.add(failed)
        session.flush()
        session.commit()
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"message": str(exc), "import_job_id": str(failed.id)},
        ) from exc


@router.get("/processes/{process_id}/imports", response_model=list[ImportJobOut])
def list_imports(process_id: uuid.UUID, org: OrgId, session: TenantSession) -> list[db.ImportJob]:
    return list(
        session.scalars(
            select(db.ImportJob)
            .where(db.ImportJob.organization_id == org, db.ImportJob.process_id == process_id)
            .order_by(db.ImportJob.created_at.desc())
        )
    )


@router.get("/processes/{process_id}/imports/{job_id}", response_model=ImportJobOut)
def get_import(
    process_id: uuid.UUID, job_id: uuid.UUID, org: OrgId, session: TenantSession
) -> db.ImportJob:
    job = session.scalar(
        select(db.ImportJob).where(
            db.ImportJob.id == job_id,
            db.ImportJob.organization_id == org,
            db.ImportJob.process_id == process_id,
        )
    )
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "import not found")
    return job


def _events(session, org: uuid.UUID, process_id: uuid.UUID):
    try:
        svc.get_process(session, org, process_id)
    except svc.NotFoundError as exc:
        raise _not_found(exc) from exc
    events = load_event_log(session, org, process_id)
    if events.empty:
        raise HTTPException(status.HTTP_409_CONFLICT, "no events imported for this process yet")
    return events


@router.get("/processes/{process_id}/map", response_model=AnalysisResult)
def process_map(
    process_id: uuid.UUID,
    org: OrgId,
    session: TenantSession,
    min_edge_frequency: Annotated[int, Query(ge=1)] = 1,
    min_activity_frequency: Annotated[int, Query(ge=1)] = 1,
) -> AnalysisResult:
    return discover_dfg(
        _events(session, org, process_id),
        min_edge_frequency=min_edge_frequency,
        min_activity_frequency=min_activity_frequency,
    )


@router.get("/processes/{process_id}/variants", response_model=AnalysisResult)
def variants(
    process_id: uuid.UUID,
    org: OrgId,
    session: TenantSession,
    top_n: Annotated[int, Query(ge=1, le=500)] = 20,
) -> AnalysisResult:
    return analyze_variants(_events(session, org, process_id), top_n=top_n)


@router.get("/processes/{process_id}/model", response_model=AnalysisResult)
def process_model(
    process_id: uuid.UUID,
    org: OrgId,
    session: TenantSession,
    noise_threshold: Annotated[float, Query(ge=0.0, le=1.0)] = 0.2,
) -> AnalysisResult:
    return discover_inductive_model(
        _events(session, org, process_id), noise_threshold=noise_threshold
    )
