"""Development-only helpers (available only when UPI_AUTH_MODE=dev)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from api.deps import AppSettings, PlainSession
from api.schemas import OrganizationCreate, OrganizationOut
from database import models as db

router = APIRouter(prefix="/dev", tags=["dev"])


def _require_dev(settings: AppSettings) -> None:
    if settings.auth_mode != "dev":
        raise HTTPException(status.HTTP_404_NOT_FOUND)


@router.get("/organizations", response_model=list[OrganizationOut])
def list_organizations(settings: AppSettings, session: PlainSession) -> list[db.Organization]:
    _require_dev(settings)
    return list(session.scalars(select(db.Organization).order_by(db.Organization.created_at)))


@router.post("/organizations", response_model=OrganizationOut, status_code=201)
def create_organization(
    body: OrganizationCreate, settings: AppSettings, session: PlainSession
) -> db.Organization:
    _require_dev(settings)
    org = db.Organization(name=body.name)
    session.add(org)
    session.flush()
    return org
