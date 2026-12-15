"""Create and read processes; seed activities and aliases from the domain config."""

from __future__ import annotations

import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from core.config import DomainConfig, load_domain_config
from database import models as db


class NotFoundError(LookupError):
    pass


def list_templates(config_dir: Path) -> list[dict[str, str]]:
    """Every ``<domain>/<name>.yaml`` under the config dir that validates."""
    out = []
    for path in sorted(config_dir.glob("*/*.yaml")):
        cfg = load_domain_config(path)
        out.append(
            {
                "id": f"{path.parent.name}/{path.stem}",
                "domain": cfg.domain,
                "process_name": cfg.process.name,
                "description": cfg.process.description or "",
            }
        )
    return out


def load_template(config_dir: Path, template_id: str) -> DomainConfig:
    parts = template_id.split("/")
    if len(parts) != 2 or not all(p and p.replace("_", "").isalnum() for p in parts):
        raise NotFoundError(f"unknown template {template_id!r}")
    path = config_dir / parts[0] / f"{parts[1]}.yaml"
    if not path.is_file():
        raise NotFoundError(f"unknown template {template_id!r}")
    return load_domain_config(path)


def create_process(
    session: Session, organization_id: uuid.UUID, config: DomainConfig, name: str | None = None
) -> db.Process:
    process = db.Process(
        organization_id=organization_id,
        name=name or config.process.name,
        description=config.process.description,
        configuration=config.model_dump(mode="json"),
    )
    session.add(process)
    session.flush()
    for activity in config.activities:
        act = db.Activity(
            process_id=process.id,
            normalized_name=activity.name,
            description=activity.label_th,
        )
        session.add(act)
        session.flush()
        for alias in activity.aliases:
            session.add(
                db.ActivityMapping(
                    process_id=process.id,
                    source_activity_name=alias,
                    normalized_activity_id=act.id,
                )
            )
    session.flush()
    return process


def get_process(session: Session, organization_id: uuid.UUID, process_id: uuid.UUID) -> db.Process:
    process = session.scalar(
        select(db.Process).where(
            db.Process.id == process_id, db.Process.organization_id == organization_id
        )
    )
    if process is None:
        raise NotFoundError("process not found")
    return process


def list_processes(session: Session, organization_id: uuid.UUID) -> list[db.Process]:
    return list(
        session.scalars(
            select(db.Process)
            .where(db.Process.organization_id == organization_id)
            .order_by(db.Process.created_at)
        )
    )


def alias_map(session: Session, process: db.Process) -> dict[str, str]:
    """Raw name -> normalized name from the activities and activity_mappings tables."""
    names = dict(
        session.execute(
            select(db.Activity.normalized_name, db.Activity.normalized_name).where(
                db.Activity.process_id == process.id
            )
        ).all()
    )
    names.update(
        session.execute(
            select(db.ActivityMapping.source_activity_name, db.Activity.normalized_name)
            .join(db.Activity, db.Activity.id == db.ActivityMapping.normalized_activity_id)
            .where(db.ActivityMapping.process_id == process.id)
        ).all()
    )
    return {k: v for k, v in names.items() if not v.startswith("UNMAPPED:")}
