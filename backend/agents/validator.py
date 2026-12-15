"""Answer Validator (docs/AgentDesign.md section 6, rule R2).

Every number written in the agent's answer must appear in a tool output (or in
the user's question, or the process context). Rounding to fewer decimals is
allowed, and a share in [0, 1] may be written as a percentage (0.75 -> 75%).
Nothing else is allowed: a number the LLM computed itself (a sum, a ratio, a
unit conversion) fails, and the agent must rewrite or fall back.

It also flags causal wording (rule R5).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

# 1,873 / 41.5 / -3 / 12.5% ; not part of a word like ORD-00112 (those come from
# tool outputs too, but we skip identifiers by requiring a non-alnum boundary).
_NUMBER = re.compile(r"(?<![\w.\-])-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|(?<![\w.\-])-?\d+(?:\.\d+)?")
_LIST_MARKER = re.compile(r"^\s*\d+[.)]\s", re.MULTILINE)
_IDENTIFIER = re.compile(r"\b[\w]*[A-Za-z_][\w]*-\d[\w\-]*|\b\w+_\w*\d\w*")

CAUSAL_PHRASES = (
    "เป็นสาเหตุ",
    "เป็นต้นเหตุ",
    "ทำให้เกิด",
    "ส่งผลให้",
    "is the cause",
    "is caused by",
    "caused by",
    "causes ",
    "root cause is",
)


@dataclass
class ValidationReport:
    ok: bool
    unsupported_numbers: list[str] = field(default_factory=list)
    causal_phrases: list[str] = field(default_factory=list)
    checked_numbers: int = 0
    missing_estimate_label: bool = False

    def feedback(self) -> str:
        parts = []
        if self.unsupported_numbers:
            parts.append(
                "These numbers are not in the tool outputs: "
                + ", ".join(self.unsupported_numbers)
                + ". Use only numbers exactly as the tools returned them (you may round)."
            )
        if self.causal_phrases:
            parts.append(
                "Do not state cause ("
                + ", ".join(self.causal_phrases)
                + "). Say the factor is related to / may contribute to the problem."
            )
        if self.missing_estimate_label:
            parts.append(
                "The answer uses simulation results: say they are estimates "
                "(ค่าประมาณ / estimate) and give their assumptions."
            )
        return " ".join(parts)


def _to_float(text: str) -> float:
    return float(text.replace(",", ""))


def _walk(value: Any) -> Iterable[Any]:
    if isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _walk(v)
    elif isinstance(value, list | tuple | set):
        for v in value:
            yield from _walk(v)
    else:
        yield value


def allowed_numbers(sources: Iterable[Any]) -> set[float]:
    """Every number found in tool outputs, the question and the context."""
    out: set[float] = set()
    for source in sources:
        for item in _walk(source):
            if isinstance(item, bool) or item is None:
                continue
            if isinstance(item, int | float):
                if math.isfinite(item):
                    out.add(float(item))
                    if 0 <= item <= 1:
                        out.add(float(item) * 100)  # share written as a percent
                continue
            if isinstance(item, datetime | date):
                item = item.isoformat()
            for m in _NUMBER.finditer(str(item)):
                out.add(_to_float(m.group()))
            for m in re.finditer(r"\d+", str(item)):  # date parts, ids
                out.add(float(m.group()))
    return out


def _matches(written: str, allowed: set[float]) -> bool:
    x = _to_float(written)
    decimals = len(written.split(".")[1]) if "." in written else 0
    tol = 0.5 * 10**-decimals + 1e-9
    return any(abs(x - v) <= tol for v in allowed)


def numbers_in(answer: str) -> list[str]:
    text = _LIST_MARKER.sub(" ", answer)
    text = _IDENTIFIER.sub(" ", text)
    return [m.group() for m in _NUMBER.finditer(text)]


ESTIMATE_WORDS = ("ค่าประมาณ", "ประมาณการ", "estimate")


def validate_answer(
    answer: str,
    sources: Iterable[Any],
    *,
    check_causal: bool = True,
    requires_estimate_label: bool = False,
) -> ValidationReport:
    """``requires_estimate_label``: the answer uses simulation results (rule R6)."""
    allowed = allowed_numbers(sources)
    written = numbers_in(answer)
    bad = [n for n in written if not _matches(n, allowed)]
    lower = answer.lower()
    causal = [p.strip() for p in CAUSAL_PHRASES if check_causal and p in lower]
    missing = requires_estimate_label and not any(w in lower for w in ESTIMATE_WORDS)
    return ValidationReport(
        ok=not bad and not causal and not missing,
        unsupported_numbers=list(dict.fromkeys(bad)),
        causal_phrases=causal,
        checked_numbers=len(written),
        missing_estimate_label=missing,
    )
