"""Read a process's events from the DB into the standard event-log DataFrame."""

from __future__ import annotations

import uuid

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from core import event_log as el
from database import models as db


def load_event_log(
    session: Session, organization_id: uuid.UUID, process_id: uuid.UUID
) -> pd.DataFrame:
    stmt = (
        select(
            db.Case.external_case_id.label(el.CASE_ID),
            db.Activity.normalized_name.label(el.ACTIVITY),
            db.Event.timestamp.label(el.TIMESTAMP),
            db.Event.event_end_time.label(el.END_TIME),
            db.Event.attributes["resource"].astext.label(el.RESOURCE),
        )
        .join(db.Case, db.Case.id == db.Event.case_id)
        .join(db.Activity, db.Activity.id == db.Event.activity_id)
        .where(
            db.Event.organization_id == organization_id,
            db.Event.process_id == process_id,
            db.Case.organization_id == organization_id,
        )
        .order_by(db.Case.external_case_id, db.Event.timestamp, db.Event.source_record_id)
    )
    rows = session.execute(stmt).all()
    df = pd.DataFrame(
        rows, columns=[el.CASE_ID, el.ACTIVITY, el.TIMESTAMP, el.END_TIME, el.RESOURCE]
    )
    df[el.TIMESTAMP] = pd.to_datetime(df[el.TIMESTAMP], utc=True)
    df[el.END_TIME] = pd.to_datetime(df[el.END_TIME], utc=True)
    df[el.SOURCE_ROW] = range(len(df))
    return df


def load_case_attributes(
    session: Session, organization_id: uuid.UUID, process_id: uuid.UUID
) -> pd.DataFrame:
    """Case attributes (from ``cases.attributes``) indexed by external case id."""
    rows = session.execute(
        select(db.Case.external_case_id, db.Case.attributes).where(
            db.Case.organization_id == organization_id, db.Case.process_id == process_id
        )
    ).all()
    frame = pd.DataFrame.from_records(
        [attrs or {} for _, attrs in rows], index=[cid for cid, _ in rows]
    )
    frame.index.name = el.CASE_ID
    return frame
