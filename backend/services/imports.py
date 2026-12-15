"""CSV upload -> validated, normalized events in the database.

Steps: parse CSV -> field mapping -> data quality + activity normalization
(pure functions in ``core``) -> persist cases/events with lineage. Every write
carries the caller's organization_id (rule R3).
"""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime
from typing import Any

import pandas as pd
from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from core import event_log as el
from core.config import DomainConfig, FieldMappingConfig
from core.data_quality import prepare_event_log
from core.normalization import ActivityNormalizer, MappingError, apply_field_mapping
from database import models as db
from services.processes import alias_map

MAX_ROWS = 1_000_000


class ImportFailed(ValueError):
    def __init__(self, message: str, job: db.ImportJob) -> None:
        super().__init__(message)
        self.job = job


def read_csv(data: bytes) -> pd.DataFrame:
    try:
        df = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError) as exc:
        raise MappingError(f"could not read CSV: {exc}") from exc
    if len(df) > MAX_ROWS:
        raise MappingError(f"file has {len(df)} rows; the limit is {MAX_ROWS}")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _typed(value: Any, kind: str) -> Any:
    if value is None or (isinstance(value, float) and pd.isna(value)) or value == "":
        return None
    if kind == "number":
        try:
            return float(value)
        except (TypeError, ValueError):
            return str(value)
    return str(value)


def _ensure_activities(
    session: Session, process: db.Process, names: set[str]
) -> dict[str, uuid.UUID]:
    existing = dict(
        session.execute(
            select(db.Activity.normalized_name, db.Activity.id).where(
                db.Activity.process_id == process.id
            )
        ).all()
    )
    for name in sorted(names - existing.keys()):
        act = db.Activity(process_id=process.id, normalized_name=name)
        session.add(act)
        session.flush()
        existing[name] = act.id
    return existing


def _save_overrides(
    session: Session, process: db.Process, overrides: dict[str, str], ids: dict[str, uuid.UUID]
) -> None:
    for raw, norm in overrides.items():
        stmt = pg_insert(db.ActivityMapping).values(
            process_id=process.id, source_activity_name=raw, normalized_activity_id=ids[norm]
        )
        session.execute(
            stmt.on_conflict_do_update(
                constraint="uq_activity_mappings_process_id_source_activity_name",
                set_={"normalized_activity_id": stmt.excluded.normalized_activity_id},
            )
        )


def run_import(
    session: Session,
    organization_id: uuid.UUID,
    process: db.Process,
    data: bytes,
    filename: str | None,
    field_mapping: FieldMappingConfig | None = None,
    activity_overrides: dict[str, str] | None = None,
    now: datetime | None = None,
) -> db.ImportJob:
    """Import one CSV. Raises ``ImportFailed`` (job already flushed as failed)."""
    config = DomainConfig.model_validate(process.configuration)
    mapping = field_mapping or config.field_mapping
    overrides = {k.strip(): v.strip() for k, v in (activity_overrides or {}).items() if k.strip()}
    job = db.ImportJob(
        organization_id=organization_id,
        process_id=process.id,
        source_filename=(filename or "")[:255] or None,
        status="pending",
        configuration={
            "field_mapping": mapping.model_dump(),
            "activity_overrides": overrides,
            "config_version": process.config_version,
        },
    )
    session.add(job)
    session.flush()

    def fail(message: str) -> ImportFailed:
        job.status = "failed"
        job.error_message = message
        job.finished_at = datetime.now(UTC)
        session.flush()
        return ImportFailed(message, job)

    try:
        raw = read_csv(data)
        attr_types = {a.name: a.type for a in config.case_attributes}
        mapped = apply_field_mapping(raw, mapping, list(attr_types))
        normalizer = ActivityNormalizer({**alias_map(session, process), **overrides})
    except (MappingError, ValueError) as exc:
        raise fail(str(exc)) from exc

    prepared = prepare_event_log(
        mapped,
        normalizer,
        source_timezone=config.process.source_timezone,
        start_activities=config.start_activities,
        end_activities=config.end_activities,
        now=now,
    )
    events, summary = prepared.events, prepared.summary
    job.rows_total = summary.total_rows
    if events.empty:
        job.data_quality_summary = summary.model_dump(mode="json")
        raise fail("no valid rows to import")

    activity_ids = _ensure_activities(
        session, process, set(events[el.ACTIVITY]) | set(overrides.values())
    )
    _save_overrides(session, process, overrides, activity_ids)

    # Cases: create the new ones; existing cases (from an earlier import) are reused.
    attr_cols = [c for c in attr_types if c in events.columns]
    firsts = events.groupby(el.CASE_ID, sort=False).first()
    rows = [
        {
            "organization_id": organization_id,
            "process_id": process.id,
            "external_case_id": str(cid),
            "attributes": {
                c: v for c in attr_cols if (v := _typed(row[c], attr_types[c])) is not None
            },
        }
        for cid, row in firsts.iterrows()
    ]
    session.execute(pg_insert(db.Case).values(rows).on_conflict_do_nothing())
    case_ids = dict(
        session.execute(
            select(db.Case.external_case_id, db.Case.id).where(
                db.Case.organization_id == organization_id,
                db.Case.process_id == process.id,
                db.Case.external_case_id.in_([r["external_case_id"] for r in rows]),
            )
        ).all()
    )

    events = events.assign(
        _case=events[el.CASE_ID].map(case_ids), _act=events[el.ACTIVITY].map(activity_ids)
    )
    # Skip events already stored by an earlier import (same case, activity, start time).
    existing = set(
        session.execute(
            select(db.Event.case_id, db.Event.activity_id, db.Event.timestamp).where(
                db.Event.organization_id == organization_id,
                db.Event.process_id == process.id,
                db.Event.case_id.in_(list(case_ids.values())),
            )
        ).all()
    )
    if existing:
        keys = zip(events["_case"], events["_act"], events[el.TIMESTAMP], strict=True)
        seen = pd.Series([(c, a, t.to_pydatetime()) in existing for c, a, t in keys])
        events = events.loc[~seen.values]
    already = summary.imported_rows - len(events)

    payload = [
        {
            "organization_id": organization_id,
            "process_id": process.id,
            "case_id": r["_case"],
            "activity_id": r["_act"],
            "timestamp": r[el.TIMESTAMP].to_pydatetime(),
            "event_end_time": None if pd.isna(r[el.END_TIME]) else r[el.END_TIME].to_pydatetime(),
            "attributes": {
                **({"resource": r[el.RESOURCE]} if not pd.isna(r[el.RESOURCE]) else {}),
                **({"dq_flags": r[el.DQ_FLAGS]} if r[el.DQ_FLAGS] else {}),
            },
            "source_record_id": None
            if pd.isna(r[el.SOURCE_RECORD_ID])
            else str(r[el.SOURCE_RECORD_ID]),
            "import_job_id": job.id,
        }
        for r in events.to_dict("records")
    ]
    for p, row in zip(payload, events[el.SOURCE_ROW], strict=True):
        if p["source_record_id"] is None:  # no id column mapped: point at the file row
            p["source_record_id"] = f"{job.id}:row-{row}"
    if payload:
        session.execute(insert(db.Event), payload)

    summary_json = summary.model_dump(mode="json")
    summary_json["already_imported_rows"] = already
    summary_json["stored_rows"] = len(payload)
    job.data_quality_summary = summary_json
    job.rows_imported = len(payload)
    job.status = "completed"
    job.finished_at = datetime.now(UTC)
    session.flush()
    return job
