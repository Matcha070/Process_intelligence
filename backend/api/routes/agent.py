"""AI agent endpoints: ask a question about one process, list past runs.

Rule R3: the organization comes from the auth context (``OrgId``) and the data
handed to the agent is loaded here, filtered by organization and process. The
LLM only sees that data through read-only tools (rule R4).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from agents.graph import ask
from agents.llm import LLMClient
from agents.tools import ToolContext
from api.deps import OrgId, TenantSession
from api.routes.analytics import _context
from core.analysis_result import AnalysisResult
from database import models as db

router = APIRouter(tags=["agent"])


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class ToolResultOut(BaseModel):
    tool: str
    args: dict[str, Any]
    result: AnalysisResult


class AskOut(BaseModel):
    run_id: uuid.UUID
    status: str
    answer: str
    language: str
    tool_trace: list[dict[str, Any]]
    results: list[ToolResultOut]
    notes: list[str]
    model: str | None


class AgentRunOut(BaseModel):
    id: uuid.UUID
    input: str
    output: str | None
    status: str
    tool_trace: list[dict[str, Any]]
    model: str | None
    created_at: datetime


def _llm(request: Request) -> LLMClient:
    llm = getattr(request.app.state, "llm", None)
    if llm is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "AI agent is not configured: set TYPHOON_API_KEY on the server",
        )
    return llm


@router.post("/processes/{process_id}/agent/ask", response_model=AskOut)
def ask_agent(
    process_id: uuid.UUID,
    body: AskIn,
    request: Request,
    org: OrgId,
    session: TenantSession,
) -> AskOut:
    """Answer a question with evidence; every number comes from a tool (rule R2)."""
    llm = _llm(request)
    ctx = _context(session, org, process_id, None, None)
    tool_ctx = ToolContext(
        organization_id=org,
        process_id=process_id,
        config=ctx.config,
        events=ctx.events,
        case_attributes=ctx.attributes,
    )
    out = ask(llm, tool_ctx, body.question)
    model = getattr(getattr(llm, "settings", None), "model", None)
    run = db.AgentRun(
        organization_id=org,
        process_id=process_id,
        input=body.question,
        output=out.answer,
        status=out.status,
        tool_trace=out.tool_trace(),
        model=model,
    )
    session.add(run)
    session.flush()
    return AskOut(
        run_id=run.id,
        status=out.status,
        answer=out.answer,
        language=out.language,
        tool_trace=out.tool_trace(),
        results=[
            ToolResultOut(tool=c.tool, args=c.args, result=c.result)
            for c in out.calls
            if c.result is not None
        ],
        notes=out.notes,
        model=model,
    )


@router.get("/processes/{process_id}/agent/runs", response_model=list[AgentRunOut])
def agent_runs(
    process_id: uuid.UUID,
    org: OrgId,
    session: TenantSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[AgentRunOut]:
    rows = session.scalars(
        select(db.AgentRun)
        .where(db.AgentRun.organization_id == org, db.AgentRun.process_id == process_id)
        .order_by(db.AgentRun.created_at.desc())
        .limit(limit)
    ).all()
    return [AgentRunOut.model_validate(r, from_attributes=True) for r in rows]
