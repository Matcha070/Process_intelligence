"""Agent tools: thin, typed wrappers around the deterministic ``core`` functions.

Rules (docs/AgentDesign.md section 4, CLAUDE.md R2-R4):

* The LLM chooses a tool and its *analysis* parameters only. Organization,
  process and user come from ``ToolContext``, which the server builds from the
  auth context; the parameter models forbid extra fields, so an LLM cannot pass
  ``organization_id`` or anything else that is not listed.
* Every tool is read-only and returns an ``AnalysisResult``.
* Which KPIs, rules and attributes exist comes from the process's domain
  config, never from code (rule R1).
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from core import event_log as el
from core.analysis_result import AnalysisResult
from core.analytics import calculate_kpi, case_table, filter_by_case_start, identify_bottlenecks
from core.analytics.kpi import case_outcomes
from core.anomaly_detection import detect_anomalies
from core.config import DomainConfig
from core.conformance import check_conformance
from core.process_discovery.variants import analyze_variants
from core.root_cause import analyze_candidate_factors, compare_case_groups


@dataclass(frozen=True)
class ToolContext:
    """Server-side context injected into every tool call (never from the LLM)."""

    organization_id: uuid.UUID
    process_id: uuid.UUID
    config: DomainConfig
    events: pd.DataFrame  # already filtered to organization_id + process_id
    case_attributes: pd.DataFrame
    user_id: str | None = None

    def data_period(self) -> tuple[datetime, datetime] | None:
        if self.events.empty:
            return None
        starts = self.events.groupby(el.CASE_ID)[el.TIMESTAMP].min()
        return starts.min().to_pydatetime(), starts.max().to_pydatetime()


class ToolError(Exception):
    """A tool could not run (bad parameters, or no data for the request)."""


class _Params(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: date | None = Field(
        None, description="only cases starting on or after this local date (YYYY-MM-DD)"
    )
    end: date | None = Field(
        None, description="only cases starting before this local date (exclusive)"
    )


class SummaryParams(_Params):
    pass


class KpiParams(_Params):
    kpi_id: str = Field(description="id of a KPI listed in the process context")
    segment_by: str | None = Field(None, description="case attribute to split the KPI by")
    trend: Literal["day", "week"] | None = None


class VariantParams(_Params):
    top_n: int = Field(10, ge=1, le=30)
    sort_by: Literal["frequency", "median_duration"] = "frequency"


class BottleneckParams(_Params):
    top_n: int = Field(5, ge=1, le=20)
    segment_by: str | None = Field(
        None, description="case attribute to split the top transitions by"
    )


class AnomalyParams(_Params):
    method: list[Literal["cycle_time_iqr", "loops"]] | None = None


class ConformanceParams(_Params):
    rule_ids: list[str] | None = Field(None, description="business rule ids; omit for all")


class CompareGroupsParams(_Params):
    group_a_filter: dict[str, str | list[str]] = Field(
        description='case-attribute filter for group A, e.g. {"region": "north"}'
    )
    group_b_filter: dict[str, str | list[str]] | None = Field(
        None, description="filter for group B; omit to compare against all other cases"
    )


class FactorParams(_Params):
    target_kpi_id: str = Field(
        description="KPI id that defines a problem case (e.g. a SLA or a rate KPI)"
    )
    attributes: list[str] | None = Field(None, description="case attributes; omit for all")


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    params: type[_Params]
    run: Callable[[ToolContext, Any, pd.DataFrame], AnalysisResult]


def _utc(d: date, tz: str) -> datetime:
    """Local midnight of ``d`` in the process timezone, as UTC (rule R8)."""
    return datetime(d.year, d.month, d.day, tzinfo=ZoneInfo(tz)).astimezone(UTC)


def _events_for(ctx: ToolContext, p: _Params) -> pd.DataFrame:
    if p.start and p.end and p.end <= p.start:
        raise ToolError("end must be after start")
    tz = ctx.config.process.source_timezone
    events = filter_by_case_start(
        ctx.events, _utc(p.start, tz) if p.start else None, _utc(p.end, tz) if p.end else None
    )
    if events.empty:
        span = ctx.data_period()
        zone = ZoneInfo(tz)
        have = (
            f"{span[0].astimezone(zone).date()} to {span[1].astimezone(zone).date()}"
            if span
            else "none"
        )
        raise ToolError(f"no cases start in the requested period (data covers {have})")
    return events


def _kpi(ctx: ToolContext, kpi_id: str):
    kpi = next((k for k in ctx.config.kpis if k.id == kpi_id), None)
    if kpi is None:
        known = ", ".join(k.id for k in ctx.config.kpis)
        raise ToolError(f"unknown KPI {kpi_id!r}; known KPIs: {known}")
    return kpi


def _check_attribute(ctx: ToolContext, name: str | None) -> None:
    if name and name not in ctx.case_attributes.columns:
        known = ", ".join(map(str, ctx.case_attributes.columns))
        raise ToolError(f"unknown case attribute {name!r}; known attributes: {known}")


def _summary(ctx: ToolContext, p: SummaryParams, events: pd.DataFrame) -> AnalysisResult:
    cases = case_table(events)
    variants = analyze_variants(events, top_n=1)
    tz = ctx.config.process.source_timezone
    kpis = []
    warnings: list[str] = []
    for k in ctx.config.kpis:
        r = calculate_kpi(events, k, case_attributes=ctx.case_attributes, timezone=tz)
        v = r.value
        kpis.append(
            {
                "kpi_id": k.id,
                "name": k.name,
                "value": v["value"],
                "unit": v["unit"],
                "target": v["target"],
                "status": v["status"],
                "n_cases": r.n_cases,
            }
        )
        warnings += [f"{k.id}: {w}" for w in r.warnings]
    return AnalysisResult(
        value={
            "process": ctx.config.process.name,
            "n_cases": int(len(cases)),
            "n_events": int(len(events)),
            "n_activities": int(events[el.ACTIVITY].nunique()),
            "n_variants": variants.value["total_variants"],
            "top_variant_case_share": (
                variants.value["variants"][0]["case_share"] if variants.value["variants"] else None
            ),
            "kpis": kpis,
        },
        method="counts of cases, events, activities and variants + every configured KPI",
        n_cases=int(len(cases)),
        period=variants.period,
        assumptions=["KPI definitions come from the process configuration"],
        warnings=warnings,
        evidence_case_ids=[],
    )


def _calculate_kpi(ctx: ToolContext, p: KpiParams, events: pd.DataFrame) -> AnalysisResult:
    kpi = _kpi(ctx, p.kpi_id)
    _check_attribute(ctx, p.segment_by)
    return calculate_kpi(
        events,
        kpi,
        case_attributes=ctx.case_attributes,
        group_by=p.segment_by,
        trend=p.trend,
        timezone=ctx.config.process.source_timezone,
    )


def _variants(ctx: ToolContext, p: VariantParams, events: pd.DataFrame) -> AnalysisResult:
    if p.sort_by == "frequency":
        return analyze_variants(events, top_n=p.top_n)
    result = analyze_variants(events, top_n=None)
    rows = sorted(result.value["variants"], key=lambda v: -(v["median_duration_hours"] or 0))[
        : p.top_n
    ]
    result.value["variants"] = rows
    result.value["sorted_by"] = "median_duration_hours (slowest first)"
    result.value["cases_covered_by_shown"] = sum(v["n_cases"] for v in rows)
    result.assumptions.append("rare variants (few cases) can have extreme durations")
    return result


def _bottlenecks(ctx: ToolContext, p: BottleneckParams, events: pd.DataFrame) -> AnalysisResult:
    _check_attribute(ctx, p.segment_by)
    return identify_bottlenecks(
        events, top_n=p.top_n, case_attributes=ctx.case_attributes, segment_by=p.segment_by
    )


def _anomalies(ctx: ToolContext, p: AnomalyParams, events: pd.DataFrame) -> AnalysisResult:
    return detect_anomalies(events, methods=p.method or ["cycle_time_iqr", "loops"])


def _conformance(ctx: ToolContext, p: ConformanceParams, events: pd.DataFrame) -> AnalysisResult:
    known = {r.id for r in ctx.config.business_rules}
    unknown = set(p.rule_ids or []) - known
    if unknown:
        raise ToolError(f"unknown rule ids {sorted(unknown)}; known: {sorted(known)}")
    return check_conformance(
        events, ctx.config.business_rules, ctx.config.reference_model, rule_ids=p.rule_ids
    )


def _compare(ctx: ToolContext, p: CompareGroupsParams, events: pd.DataFrame) -> AnalysisResult:
    for name in [*p.group_a_filter, *(p.group_b_filter or {})]:
        _check_attribute(ctx, name)
    return compare_case_groups(events, ctx.case_attributes, p.group_a_filter, p.group_b_filter)


def _factors(ctx: ToolContext, p: FactorParams, events: pd.DataFrame) -> AnalysisResult:
    kpi = _kpi(ctx, p.target_kpi_id)
    for name in p.attributes or []:
        _check_attribute(ctx, name)
    try:
        outcome = case_outcomes(events, kpi, case_attributes=ctx.case_attributes)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    result = analyze_candidate_factors(
        outcome.flag,
        ctx.case_attributes,
        attributes=p.attributes,
        outcome_definition=outcome.definition,
        period_span=case_period(events),
        extra_assumptions=outcome.assumptions,
        extra_warnings=outcome.warnings,
    )
    result.filters["target_kpi_id"] = kpi.id
    return result


def case_period(events: pd.DataFrame) -> tuple[datetime, datetime] | None:
    if events.empty:
        return None
    return events[el.TIMESTAMP].min().to_pydatetime(), events[el.TIMESTAMP].max().to_pydatetime()


TOOLS: dict[str, Tool] = {
    t.name: t
    for t in (
        Tool(
            "get_process_summary",
            "Overview: number of cases, events, activities, variants and every KPI value.",
            SummaryParams,
            _summary,
        ),
        Tool(
            "calculate_kpi",
            "One KPI from the process config, optionally split by a case attribute or "
            "over time (day/week).",
            KpiParams,
            _calculate_kpi,
        ),
        Tool(
            "get_process_variants",
            "Process variants (paths) with case counts and durations; sort by frequency or "
            "by median duration (slowest first).",
            VariantParams,
            _variants,
        ),
        Tool(
            "identify_bottlenecks",
            "Transitions with the longest median waiting time, waiting time before each "
            "activity, and segment hotspots (attribute values that wait much longer).",
            BottleneckParams,
            _bottlenecks,
        ),
        Tool(
            "detect_anomalies",
            "Cases with unusually long cycle time (IQR) or unusually repeated activities.",
            AnomalyParams,
            _anomalies,
        ),
        Tool(
            "check_conformance",
            "Business-rule violations and deviations from the reference model (happy path).",
            ConformanceParams,
            _conformance,
        ),
        Tool(
            "compare_case_groups",
            "Compare cycle and waiting time of two groups of cases chosen by case attributes.",
            CompareGroupsParams,
            _compare,
        ),
        Tool(
            "analyze_candidate_factors",
            "Rank case attributes by association with problem cases of a KPI (e.g. late "
            "or failed cases). Association only, not cause.",
            FactorParams,
            _factors,
        ),
    )
}


@dataclass
class ToolCall:
    """One executed tool call, for the trace and the answer validator."""

    tool: str
    args: dict[str, Any]
    result: AnalysisResult | None = None
    error: str | None = None
    duration_ms: int = 0

    def trace(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "tool": self.tool,
            "args": self.args,
            "duration_ms": self.duration_ms,
        }
        if self.error:
            out["error"] = self.error
        if self.result is not None:
            out["method"] = self.result.method
            out["n_cases"] = self.result.n_cases
            out["warnings"] = self.result.warnings
        return out


def run_tool(ctx: ToolContext, name: str, args: dict[str, Any] | None) -> ToolCall:
    """Validate the LLM's arguments and run one tool. Never raises."""
    args = dict(args or {})
    call = ToolCall(tool=name, args=args)
    started = time.perf_counter()
    try:
        tool = TOOLS.get(name)
        if tool is None:
            raise ToolError(f"unknown tool {name!r}")
        try:
            params = tool.params.model_validate(args)
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(map(str, e['loc'])) or 'args'}: {e['msg']}" for e in exc.errors()
            )
            raise ToolError(f"invalid arguments: {problems}") from exc
        events = _events_for(ctx, params)
        result = tool.run(ctx, params, events)
        if params.start or params.end:
            result.filters["case_start_from"] = params.start.isoformat() if params.start else None
            result.filters["case_start_before"] = params.end.isoformat() if params.end else None
        call.result = result
    except ToolError as exc:
        call.error = str(exc)
    finally:
        call.duration_ms = int((time.perf_counter() - started) * 1000)
    return call


def tool_catalog() -> list[dict[str, Any]]:
    """Name, description and JSON schema of each tool's parameters (for the planner)."""
    return [
        {
            "name": t.name,
            "description": t.description,
            "parameters": t.params.model_json_schema(),
        }
        for t in TOOLS.values()
    ]


def process_context(ctx: ToolContext) -> dict[str, Any]:
    """What the planner may know about the process: names and ids, no figures."""
    span = ctx.data_period()
    cfg = ctx.config
    tz = ZoneInfo(cfg.process.source_timezone)
    return {
        "process": cfg.process.name,
        "description": cfg.process.description,
        "case_label": cfg.process.case_label,
        "timezone": cfg.process.source_timezone,
        "data_period": (
            {
                "first_case_start": span[0].astimezone(tz).date().isoformat(),
                "last_case_start": span[1].astimezone(tz).date().isoformat(),
                "timezone": cfg.process.source_timezone,
            }
            if span
            else None
        ),
        "kpis": [{"id": k.id, "name": k.name, "type": k.type, "unit": k.unit} for k in cfg.kpis],
        "business_rules": [{"id": r.id, "name": r.name} for r in cfg.business_rules],
        "case_attributes": [str(c) for c in ctx.case_attributes.columns],
        "activities": sorted(map(str, ctx.events[el.ACTIVITY].dropna().unique())),
        "glossary": dict(cfg.glossary or {}),
    }
