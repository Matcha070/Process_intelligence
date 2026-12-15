"""Load a raw event-log CSV into the core tables, using a domain config.

Every row is mapped through the config (field_mapping + activity aliases) and
validated as a `core.event_schema.Event` before anything is written. Times are
stored in UTC (rule R8). The raw source row id goes to events.source_record_id
for lineage, and the raw resource name to events.attributes.resource, because
the resources table does not exist yet.

This is a development helper for Phase 1 (synthetic data). The real import path
is the upload API in Phase 2.

Usage:
    DATABASE_URL=postgresql+psycopg://upi:upi@localhost:5432/upi \\
        python scripts/load_events_to_db.py datasets/ecommerce/orders_events.csv \\
        --config backend/domain_config/ecommerce/order_to_delivery.yaml --org "Demo Org"
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from core.event_schema import Event  # noqa: E402
from database import models as db  # noqa: E402


def read_events(csv_path: Path, config: dict[str, Any]) -> tuple[list[Event], dict[str, dict]]:
    """Map and validate every CSV row. Raises ValueError listing the bad rows."""
    fm = config["field_mapping"]
    to_name: dict[str, str] = {}
    for a in config["activities"]:
        to_name[a["name"]] = a["name"]
        for alias in a.get("aliases") or []:
            to_name[alias] = a["name"]
    attr_names = [a["name"] for a in config.get("case_attributes", [])]

    events: list[Event] = []
    case_attrs: dict[str, dict] = {}
    errors: list[str] = []
    with csv_path.open(encoding="utf-8") as f:
        for lineno, row in enumerate(csv.DictReader(f), start=2):
            raw = row[fm["activity"]]
            try:
                if raw not in to_name:
                    raise ValueError(f"activity {raw!r} is not in the config mapping")
                ev = Event(
                    case_id=row[fm["case_id"]],
                    activity=to_name[raw],
                    timestamp=row[fm["timestamp"]],
                    event_end_time=row.get(fm.get("event_end_time", ""), None) or None,
                    resource_id=row.get(fm.get("resource_id", ""), None) or None,
                    event_id=row.get("source_event_id") or f"line-{lineno}",
                )
            except Exception as exc:  # noqa: BLE001 - report every bad row
                errors.append(f"line {lineno}: {exc}")
                continue
            events.append(ev)
            case_attrs.setdefault(ev.case_id, {k: _typed(row[k]) for k in attr_names if k in row})
    if errors:
        raise ValueError(f"{len(errors)} invalid rows, first: {errors[:5]}")
    return events, case_attrs


def _typed(value: str) -> Any:
    try:
        return float(value) if "." in value else int(value)
    except ValueError:
        return value


def load(
    session: Session, events: list[Event], case_attrs: dict[str, dict], config: dict, org: str
) -> dict[str, int]:
    """Insert into organizations/processes/activities/cases/events. Returns counts."""
    organization = session.scalar(select(db.Organization).where(db.Organization.name == org))
    if organization is None:
        organization = db.Organization(name=org)
        session.add(organization)
        session.flush()

    pname = config["process"]["name"]
    process = session.scalar(
        select(db.Process).where(
            db.Process.organization_id == organization.id, db.Process.name == pname
        )
    )
    if process is None:
        process = db.Process(
            organization_id=organization.id,
            name=pname,
            description=config["process"].get("description"),
        )
        session.add(process)
        session.flush()
    if session.scalar(select(db.Case.id).where(db.Case.process_id == process.id).limit(1)):
        raise RuntimeError(f"process {pname!r} of {org!r} already has cases; use an empty DB")

    activity_ids: dict[str, Any] = {}
    for a in config["activities"]:
        act = db.Activity(process_id=process.id, normalized_name=a["name"])
        session.add(act)
        session.flush()
        activity_ids[a["name"]] = act.id

    case_ids: dict[str, Any] = {}
    for ext_id, attrs in case_attrs.items():
        case = db.Case(
            organization_id=organization.id,
            process_id=process.id,
            external_case_id=ext_id,
            attributes=attrs,
        )
        session.add(case)
        session.flush()
        case_ids[ext_id] = case.id

    session.add_all(
        db.Event(
            organization_id=organization.id,
            process_id=process.id,
            case_id=case_ids[ev.case_id],
            activity_id=activity_ids[ev.activity],
            timestamp=ev.timestamp,
            event_end_time=ev.event_end_time,
            attributes={"resource": ev.resource_id} if ev.resource_id else {},
            source_record_id=ev.event_id,
        )
        for ev in events
    )
    session.flush()
    return {"cases": len(case_ids), "events": len(events), "activities": len(activity_ids)}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Load a raw event CSV into the database.")
    p.add_argument("csv", type=Path)
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--org", default="Demo Org", help="organization name to load into")
    p.add_argument("--database-url", default=os.environ.get("DATABASE_URL"))
    args = p.parse_args(argv)
    if not args.database_url:
        p.error("set DATABASE_URL or pass --database-url")

    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    events, case_attrs = read_events(args.csv, config)
    engine = create_engine(args.database_url)
    with Session(engine) as session, session.begin():
        counts = load(session, events, case_attrs, config, args.org)
    engine.dispose()
    print(f"loaded {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
