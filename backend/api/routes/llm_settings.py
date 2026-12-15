"""Per-organization LLM API key, entered in the web app (ADR-016).

* The key is encrypted at rest (``services.secrets``) and never returned: the
  API only shows whether a key is set and its last 4 characters.
* The endpoint URL is not settable here (server config only), so a stored key
  can only be sent to the configured provider.
* Who may change it: until real auth exists (ADR-010) anyone with the
  organization's dev header is treated as its admin. With real auth this must
  require the admin role.
"""

from __future__ import annotations

import os
import re
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.llm import DEFAULT_MODEL, LLMClient, LLMError, LLMSettings, TyphoonClient
from api.deps import OrgId, TenantSession
from database import models as db
from services import secrets

router = APIRouter(tags=["settings"])

_MODEL = re.compile(r"^[A-Za-z0-9._:/\-]{1,128}$")


class LlmSettingsOut(BaseModel):
    provider: str = "typhoon"
    configured: bool
    source: Literal["organization", "server", "none"]
    key_hint: str | None = None
    model: str
    updated_at: datetime | None = None


class LlmSettingsIn(BaseModel):
    api_key: str = Field(min_length=8, max_length=512)
    model: str | None = Field(None, max_length=128)

    @field_validator("api_key")
    @classmethod
    def no_spaces(cls, v: str) -> str:
        v = v.strip()
        if not v or any(c.isspace() for c in v):
            raise ValueError("API key must not contain spaces")
        return v

    @field_validator("model")
    @classmethod
    def model_name(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        if not _MODEL.match(v.strip()):
            raise ValueError("model name has invalid characters")
        return v.strip()


class LlmTestOut(BaseModel):
    ok: bool
    model: str
    message: str


def _credential(session: Session, org: uuid.UUID) -> db.LlmCredential | None:
    return session.scalar(select(db.LlmCredential).where(db.LlmCredential.organization_id == org))


def _server_model() -> str:
    return os.environ.get("TYPHOON_MODEL", DEFAULT_MODEL)


def resolve_llm(request: Request, session: Session, org: uuid.UUID) -> tuple[LLMClient, str]:
    """The organization's own key first, then the server's env key; 503 if none."""
    cred = _credential(session, org)
    if cred is not None:
        try:
            key = secrets.decrypt(cred.encrypted_api_key)
        except secrets.SecretError as exc:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "the saved API key cannot be read (server key changed); enter it again",
            ) from exc
        settings = LLMSettings.for_key(key, cred.model)
        return request.app.state.llm_factory(settings), settings.model
    llm = getattr(request.app.state, "llm", None)
    if llm is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "AI agent is not configured: add a Typhoon API key in the AI settings "
            "or set TYPHOON_API_KEY on the server",
        )
    model = getattr(getattr(llm, "settings", None), "model", None) or _server_model()
    return llm, model


def _out(request: Request, cred: db.LlmCredential | None) -> LlmSettingsOut:
    if cred is not None:
        return LlmSettingsOut(
            configured=True,
            source="organization",
            key_hint=cred.key_hint,
            model=cred.model or _server_model(),
            updated_at=cred.updated_at,
        )
    server = getattr(request.app.state, "llm", None) is not None
    return LlmSettingsOut(
        configured=server, source="server" if server else "none", model=_server_model()
    )


@router.get("/settings/llm", response_model=LlmSettingsOut)
def get_llm_settings(request: Request, org: OrgId, session: TenantSession) -> LlmSettingsOut:
    return _out(request, _credential(session, org))


@router.put("/settings/llm", response_model=LlmSettingsOut)
def put_llm_settings(
    body: LlmSettingsIn, request: Request, org: OrgId, session: TenantSession
) -> LlmSettingsOut:
    cred = _credential(session, org)
    if cred is None:
        cred = db.LlmCredential(organization_id=org)
        session.add(cred)
    cred.provider = "typhoon"
    cred.encrypted_api_key = secrets.encrypt(body.api_key)
    cred.key_hint = secrets.mask(body.api_key)
    cred.model = body.model
    session.flush()
    session.refresh(cred)
    return _out(request, cred)


@router.delete("/settings/llm", response_model=LlmSettingsOut)
def delete_llm_settings(request: Request, org: OrgId, session: TenantSession) -> LlmSettingsOut:
    cred = _credential(session, org)
    if cred is not None:
        session.delete(cred)
        session.flush()
    return _out(request, None)


@router.post("/settings/llm/test", response_model=LlmTestOut)
def test_llm_settings(request: Request, org: OrgId, session: TenantSession) -> LlmTestOut:
    """Send one tiny request with the active key to check it works."""
    llm, model = resolve_llm(request, session, org)
    try:
        llm.chat([{"role": "user", "content": "Reply with the single word: OK"}])
    except LLMError as exc:
        return LlmTestOut(ok=False, model=model, message=str(exc))
    return LlmTestOut(ok=True, model=model, message="connected")


def default_llm_factory(settings: LLMSettings) -> LLMClient:
    return TyphoonClient(settings)
