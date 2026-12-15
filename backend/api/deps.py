"""FastAPI dependencies: settings, DB session, and the caller's organization.

Rule R3: organization_id comes only from the server-side auth context. Until
real auth (Phase 6), ``UPI_AUTH_MODE=dev`` reads it from the
``X-Organization-Id`` header for local development; any other mode refuses.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from api.settings import Settings
from database import models as db
from services.tenancy import set_current_org


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_sessionmaker(request: Request) -> sessionmaker[Session]:
    return request.app.state.sessionmaker


def get_org_id(
    settings: Annotated[Settings, Depends(get_settings)],
    x_organization_id: Annotated[str | None, Header()] = None,
) -> uuid.UUID:
    if settings.auth_mode != "dev":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "authentication is not configured")
    if not x_organization_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing X-Organization-Id header")
    try:
        return uuid.UUID(x_organization_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid organization id") from exc


def get_tenant_session(
    org_id: Annotated[uuid.UUID, Depends(get_org_id)],
    maker: Annotated[sessionmaker[Session], Depends(get_sessionmaker)],
) -> Iterator[Session]:
    """One transaction per request, with RLS scoped to the caller's org."""
    with maker() as session, session.begin():
        if session.get(db.Organization, org_id) is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "unknown organization")
        set_current_org(session, org_id)
        yield session


def get_plain_session(
    maker: Annotated[sessionmaker[Session], Depends(get_sessionmaker)],
) -> Iterator[Session]:
    with maker() as session, session.begin():
        yield session


OrgId = Annotated[uuid.UUID, Depends(get_org_id)]
TenantSession = Annotated[Session, Depends(get_tenant_session)]
PlainSession = Annotated[Session, Depends(get_plain_session)]
AppSettings = Annotated[Settings, Depends(get_settings)]

__all__ = ["AppSettings", "OrgId", "PlainSession", "TenantSession", "select"]
