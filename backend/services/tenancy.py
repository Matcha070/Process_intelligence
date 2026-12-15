"""Per-transaction tenant context for row-level security (rule R3).

The org id always comes from the server-side auth context, never from an LLM or
a request body. Queries also filter on organization_id explicitly, so isolation
does not depend on RLS alone (the dev DB user is a superuser and bypasses RLS).
"""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session


def set_current_org(session: Session, organization_id: uuid.UUID) -> None:
    """Scope RLS to this org for the current transaction (like SET LOCAL)."""
    session.execute(
        text("SELECT set_config('app.current_org_id', :org, true)"),
        {"org": str(organization_id)},
    )
