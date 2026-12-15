"""Standard result envelope for every analysis function and agent tool.

See CLAUDE.md section 4 and docs/AgentDesign.md. Numbers in ``value`` are always
computed deterministically by code, never by an LLM (rule R2).
"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

MAX_EVIDENCE_CASES = 10


class AnalysisResult(BaseModel):
    value: Any
    method: str
    n_cases: int = Field(ge=0)
    period: tuple[datetime, datetime] | None = None
    filters: dict[str, Any] = Field(default_factory=dict)
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    evidence_case_ids: list[str] = Field(default_factory=list, max_length=MAX_EVIDENCE_CASES)
