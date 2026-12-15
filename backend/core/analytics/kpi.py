"""Declarative KPI engine (ADR-003, docs/DomainConfig.md section 2).

Each KPI type turns the event log into *observations* (one row per case, or per
event for activity-level KPIs) and a reducer turns observations into a number.
The same reducer then gives the overall value, the value per segment (a case
attribute) and the value per week or day (trend), so all three always agree.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import pandas as pd

from core import event_log as el
from core.analysis_result import MAX_EVIDENCE_CASES, AnalysisResult
from core.analytics.timing import TIME_ASSUMPTIONS, case_table, has_end_times, transitions
from core.config.analytics_config import (
    ActivityDurationKpi,
    AttributeSumPerCaseKpi,
    CaseRateWithActivityKpi,
    DurationBetweenKpi,
    KpiDefinition,
    ReworkRateKpi,
    SlaComplianceKpi,
    ThroughputKpi,
    WaitingBeforeKpi,
    parse_duration,
)
from core.process_discovery._common import hours, ordered, period, r3

Trend = Literal["day", "week"]

_HOURS_PER_UNIT = {
    "seconds": 1 / 3600,
    "minutes": 1 / 60,
    "hours": 1.0,
    "days": 24.0,
    "weeks": 168.0,
}
MAX_SEGMENTS = 50


@dataclass
class _Obs:
    """Observations of one KPI: case_id, value and the time used for trends."""

    frame: pd.DataFrame  # columns: case_id, value, time
    kind: Literal["duration", "rate", "count", "number"]
    method: str
    aggregate: str = "median"
    bad_when: Literal["high", "true", "false", "none"] = "high"
    assumptions: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _aggregate(values: pd.Series, how: str) -> float:
    values = values.dropna()
    if values.empty:
        return float("nan")
    if how == "p90":
        return float(values.quantile(0.9))
    return float(getattr(values, how)())


def _first_times(df: pd.DataFrame, activity: str, column: str = el.TIMESTAMP) -> pd.Series:
    rows = df[df[el.ACTIVITY] == activity]
    return rows.groupby(el.CASE_ID, sort=False)[column].first()


def _frame(case_id: Any, value: Any, time: Any) -> pd.DataFrame:
    return pd.DataFrame({el.CASE_ID: case_id, "value": value, "time": time})


def _between(
    df: pd.DataFrame, cases: pd.DataFrame, src: str, dst: str, include_incomplete: bool
) -> tuple[pd.DataFrame, int]:
    """Hours from the first ``src`` start to the end of the first ``dst``.

    Returns observations and the number of incomplete cases (no ``dst``).
    """
    start = _first_times(df, src)
    dst_rows = df[df[el.ACTIVITY] == dst].assign(
        _end=lambda d: d[el.END_TIME].fillna(d[el.TIMESTAMP])
    )
    finish = dst_rows.groupby(el.CASE_ID, sort=False)["_end"].first()
    idx = start.index
    finish = finish.reindex(idx)
    incomplete = int(finish.isna().sum())
    if include_incomplete:
        finish = finish.fillna(cases[[el.CASE_ID, "case_end"]].set_index(el.CASE_ID)["case_end"])
    value = hours(finish - start)
    obs = _frame(idx.astype(str), value.to_numpy(), start.to_numpy())
    return obs.dropna(subset=["value"]), incomplete


def _observe(df: pd.DataFrame, kpi: KpiDefinition, attrs: pd.DataFrame | None) -> _Obs:
    cases = case_table(df).rename_axis(el.CASE_ID).reset_index()
    case_start = cases.set_index(el.CASE_ID)["case_start"]
    with_end = has_end_times(df)

    if isinstance(kpi, DurationBetweenKpi):
        obs, incomplete = _between(df, cases, kpi.from_, kpi.to, kpi.include_incomplete)
        notes = [f"duration = end of first '{kpi.to}' - start of first '{kpi.from_}'"]
        warns = []
        if incomplete:
            if kpi.include_incomplete:
                notes.append(f"{incomplete} cases without '{kpi.to}' use their last event time")
            else:
                warns.append(f"{incomplete} cases without '{kpi.to}' are excluded (incomplete)")
        return _Obs(
            obs, "duration", f"{kpi.aggregate} duration", kpi.aggregate, "high", notes, warns
        )

    if isinstance(kpi, SlaComplianceKpi):
        limit = parse_duration(kpi.max_duration).total_seconds() / 3600
        obs, incomplete = _between(df, cases, kpi.from_, kpi.to, kpi.include_incomplete)
        obs["value"] = obs["value"] <= limit
        notes = [
            f"compliant = '{kpi.from_}' -> '{kpi.to}' within {kpi.max_duration}",
            "rate = compliant cases / cases measured",
        ]
        warns = [f"{incomplete} cases without '{kpi.to}' are excluded"] if incomplete else []
        return _Obs(obs, "rate", "share of cases within the limit", "mean", "false", notes, warns)

    if isinstance(kpi, ActivityDurationKpi):
        rows = df[df[el.ACTIVITY] == kpi.activity]
        value = hours(rows[el.END_TIME] - rows[el.TIMESTAMP]).clip(lower=0)
        obs = _frame(rows[el.CASE_ID].astype(str), value, rows[el.CASE_ID].map(case_start))
        warns = [] if with_end else ["no event end times: activity duration cannot be measured"]
        notes = [f"one observation per '{kpi.activity}' event: end - start"]
        return _Obs(
            obs.dropna(subset=["value"]), "duration", f"{kpi.aggregate} activity duration",
            kpi.aggregate, "high", notes, warns,
        )  # fmt: skip

    if isinstance(kpi, WaitingBeforeKpi):
        tr = transitions(df)
        rows = tr[tr["target"] == kpi.activity]
        obs = _frame(
            rows[el.CASE_ID].astype(str), rows["wait_hours"], rows[el.CASE_ID].map(case_start)
        )
        notes = [
            f"one observation per '{kpi.activity}' event that has a previous event",
            TIME_ASSUMPTIONS[1],
        ]
        warns = [] if with_end else ["no event end times: waits include processing time"]
        return _Obs(
            obs, "duration", f"{kpi.aggregate} waiting time", kpi.aggregate, "high", notes, warns
        )

    if isinstance(kpi, CaseRateWithActivityKpi):
        acts = kpi.activity_list()
        hit = df[df[el.ACTIVITY].isin(acts)].groupby(el.CASE_ID).size()
        flag = cases[el.CASE_ID].isin(hit.index.astype(str))
        obs = _frame(cases[el.CASE_ID], flag, cases["case_start"])
        notes = [f"rate = cases with any of {acts} / all cases"]
        return _Obs(obs, "rate", "share of cases with the activity", "mean", "true", notes)

    if isinstance(kpi, ReworkRateKpi):
        rows = df if not kpi.activities else df[df[el.ACTIVITY].isin(kpi.activities)]
        counts = rows.groupby([el.CASE_ID, el.ACTIVITY]).size()
        rework = counts[counts > 1].index.get_level_values(0).astype(str).unique()
        obs = _frame(cases[el.CASE_ID], cases[el.CASE_ID].isin(rework), cases["case_start"])
        scope = kpi.activities or "any activity"
        notes = [f"rework = the same activity ({scope}) occurs more than once in a case"]
        return _Obs(obs, "rate", "share of cases with a repeated activity", "mean", "true", notes)

    if isinstance(kpi, ThroughputKpi):
        acts = kpi.activity_list()
        done = df[df[el.ACTIVITY].isin(acts)].assign(
            _end=lambda d: d[el.END_TIME].fillna(d[el.TIMESTAMP])
        )
        first_done = done.groupby(el.CASE_ID, sort=False)["_end"].first()
        obs = _frame(first_done.index.astype(str), 1, first_done.to_numpy())
        notes = [
            f"throughput = cases reaching {acts} per {kpi.per}",
            "a case counts once, at its first end activity",
        ]
        return _Obs(obs, "count", f"cases closed per {kpi.per}", "sum", "none", notes)

    if isinstance(kpi, AttributeSumPerCaseKpi):
        notes = [f"case attribute '{kpi.attribute}' per case"]
        if attrs is None or kpi.attribute not in attrs.columns:
            empty = _frame([], [], [])
            warns = [f"case attribute '{kpi.attribute}' not found"]
            return _Obs(empty, "number", kpi.aggregate, kpi.aggregate, "high", notes, warns)
        value = pd.to_numeric(attrs[kpi.attribute], errors="coerce").reindex(cases[el.CASE_ID])
        obs = _frame(cases[el.CASE_ID], value.to_numpy(), cases["case_start"])
        return _Obs(
            obs.dropna(subset=["value"]), "number", f"{kpi.aggregate} of a case attribute",
            kpi.aggregate, "high", notes,
        )  # fmt: skip

    raise ValueError(f"unsupported KPI type {kpi.type!r}")  # pragma: no cover


def _reducer(obs: _Obs, kpi: KpiDefinition, span_days: float) -> Callable[[pd.DataFrame], float]:
    unit = (kpi.unit or "").lower()
    if obs.kind == "duration":
        per_unit = _HOURS_PER_UNIT.get(unit, 1.0)
        return lambda f: _aggregate(f["value"].astype(float), obs.aggregate) / per_unit
    if obs.kind == "rate":
        scale = 1.0 if unit in ("ratio", "share") else 100.0
        return lambda f: float(f["value"].astype(float).mean()) * scale if len(f) else float("nan")
    if obs.kind == "count":
        per_days = 7.0 if isinstance(kpi, ThroughputKpi) and kpi.per == "week" else 1.0
        return lambda f: len(f) / max(span_days / per_days, 1e-9)
    return lambda f: _aggregate(f["value"].astype(float), obs.aggregate)


def _status(kpi: KpiDefinition, value: float | None) -> str | None:
    if value is None or kpi.target is None or kpi.direction is None:
        return None
    lower = kpi.direction == "lower_is_better"
    if (value <= kpi.target) if lower else (value >= kpi.target):
        return "on_target"
    if kpi.warning_threshold is not None and (
        (value <= kpi.warning_threshold) if lower else (value >= kpi.warning_threshold)
    ):
        return "warning"
    return "off_target"


def _bucket(times: pd.Series, trend: Trend, timezone: str) -> pd.Series:
    local = pd.to_datetime(times, utc=True).dt.tz_convert(timezone).dt.tz_localize(None)
    freq = "W-SUN" if trend == "week" else "D"
    return local.dt.to_period(freq).dt.start_time.dt.strftime("%Y-%m-%d")


def _evidence(obs: _Obs) -> list[str]:
    f = obs.frame
    if f.empty or obs.bad_when == "none":
        return []
    if obs.bad_when == "high":
        picked = f.sort_values("value", ascending=False)
    else:
        picked = f[f["value"].astype(bool) == (obs.bad_when == "true")]
    return picked[el.CASE_ID].astype(str).drop_duplicates().head(MAX_EVIDENCE_CASES).tolist()


def calculate_kpi(
    events: pd.DataFrame,
    kpi: KpiDefinition,
    *,
    case_attributes: pd.DataFrame | None = None,
    group_by: str | None = None,
    trend: Trend | None = None,
    timezone: str = "UTC",
) -> AnalysisResult:
    """Compute one KPI; optionally split it by a case attribute and over time.

    ``case_attributes`` is indexed by case_id with one column per attribute.
    Trend buckets are calendar days or Monday-start weeks in ``timezone``.
    """
    df = ordered(events)
    df[el.CASE_ID] = df[el.CASE_ID].astype(str)
    attrs = None
    if case_attributes is not None:
        attrs = case_attributes.copy()
        attrs.index = attrs.index.astype(str)
    obs = _observe(df, kpi, attrs)
    span = period(df)
    span_days = (span[1] - span[0]).total_seconds() / 86400 if span else 0.0
    reduce = _reducer(obs, kpi, span_days)
    f = obs.frame

    value = r3(reduce(f)) if len(f) else None
    out: dict[str, Any] = {
        "kpi_id": kpi.id,
        "name": kpi.name,
        "type": kpi.type,
        "value": value,
        "unit": kpi.unit or ("hours" if obs.kind == "duration" else None),
        "target": kpi.target,
        "warning_threshold": kpi.warning_threshold,
        "direction": kpi.direction,
        "status": _status(kpi, value),
        "n_observations": len(f),
    }
    warnings = list(obs.warnings)
    assumptions = list(obs.assumptions)

    if group_by:
        if attrs is None or group_by not in attrs.columns:
            warnings.append(f"case attribute '{group_by}' not found; no segments")
            out["segments"] = []
        else:
            key = f[el.CASE_ID].map(attrs[group_by]).fillna("(missing)").astype(str)
            segs = []
            for name, part in f.groupby(key):
                v = r3(reduce(part))
                segs.append(
                    {
                        "segment": name,
                        "value": v,
                        "n_cases": int(part[el.CASE_ID].nunique()),
                        "status": _status(kpi, v),
                    }
                )
            segs.sort(key=lambda s: (s["value"] is None, -(s["value"] or 0)))
            if len(segs) > MAX_SEGMENTS:
                warnings.append(f"showing {MAX_SEGMENTS} of {len(segs)} segments")
            out["group_by"] = group_by
            out["segments"] = segs[:MAX_SEGMENTS]
            assumptions.append("segment differences show association, not cause")

    if trend:
        bucket_days = 7.0 if trend == "week" else 1.0
        bucket_reduce = _reducer(obs, kpi, bucket_days) if obs.kind == "count" else reduce
        key = _bucket(f["time"], trend, timezone) if len(f) else pd.Series(dtype=str)
        out["trend"] = [
            {
                "period_start": name,
                "value": r3(bucket_reduce(part)),
                "n_cases": int(part[el.CASE_ID].nunique()),
            }
            for name, part in f.groupby(key)
        ]
        out["trend_unit"] = trend
        time_basis = "case closing time" if obs.kind == "count" else "case start"
        assumptions.append(f"trend buckets by {time_basis}, {trend}s in {timezone}")
        if obs.kind == "count":
            assumptions.append("first and last buckets may be partial periods")

    return AnalysisResult(
        value=out,
        method=f"{kpi.type}: {obs.method}",
        n_cases=int(f[el.CASE_ID].nunique()) if len(f) else 0,
        period=span,
        filters={"kpi_id": kpi.id, "group_by": group_by, "trend": trend},
        assumptions=assumptions,
        warnings=warnings,
        evidence_case_ids=_evidence(obs),
    )


def calculate_kpis(
    events: pd.DataFrame,
    kpis: Sequence[KpiDefinition],
    **kwargs: Any,
) -> list[AnalysisResult]:
    return [calculate_kpi(events, kpi, **kwargs) for kpi in kpis]


@dataclass
class CaseOutcome:
    """Per-case "problem" flag derived from one KPI (input for root-cause analysis)."""

    flag: pd.Series  # bool, indexed by case_id (True = the case counts against the KPI)
    definition: str
    assumptions: list[str]
    warnings: list[str]


def case_outcomes(
    events: pd.DataFrame,
    kpi: KpiDefinition,
    *,
    case_attributes: pd.DataFrame | None = None,
    high_quantile: float = 0.75,
) -> CaseOutcome:
    """Mark each measured case as a problem case for ``kpi`` (or not).

    * rate KPIs: the case is a problem when it is on the bad side of the rate
      (e.g. not within the SLA, or has the activity that the rate counts).
    * duration/number KPIs: the case value (max per case when a case has several
      observations) is above the KPI target when ``lower_is_better`` and a
      target is set, otherwise above the ``high_quantile`` of all cases.
    Cases with no observation (e.g. incomplete) are left out.
    """
    df = ordered(events)
    df[el.CASE_ID] = df[el.CASE_ID].astype(str)
    attrs = None
    if case_attributes is not None:
        attrs = case_attributes.copy()
        attrs.index = attrs.index.astype(str)
    obs = _observe(df, kpi, attrs)
    f = obs.frame
    assumptions = list(obs.assumptions)
    if obs.bad_when in ("true", "false"):
        per_case = f.groupby(el.CASE_ID)["value"].agg(lambda s: bool(s.astype(bool).any()))
        flag = per_case if obs.bad_when == "true" else ~per_case
        side = "has" if obs.bad_when == "true" else "does not meet"
        definition = f"problem case = case that {side} the condition of KPI '{kpi.id}'"
    elif obs.kind == "count":
        raise ValueError(f"KPI {kpi.id!r} counts cases over time; it has no per-case outcome")
    else:
        per_case = f.groupby(el.CASE_ID)["value"].max().astype(float)
        target = kpi.target
        if target is not None and kpi.direction == "lower_is_better":
            # duration observations are in hours; the target is in the KPI's unit
            scale = _HOURS_PER_UNIT.get(kpi.unit or "hours", 1.0) if obs.kind == "duration" else 1
            limit = target * scale
            definition = f"problem case = value of '{kpi.id}' above the target {target}"
        else:
            limit = float(per_case.quantile(high_quantile)) if len(per_case) else float("nan")
            definition = (
                f"problem case = value of '{kpi.id}' above the {int(high_quantile * 100)}th "
                "percentile of all cases"
            )
            assumptions.append(
                f"KPI '{kpi.id}' has no lower-is-better target, so the top "
                f"{100 - int(high_quantile * 100)}% of cases count as problem cases"
            )
        flag = per_case > limit
        if per_case.index.size and f.groupby(el.CASE_ID).size().max() > 1:
            assumptions.append("cases with several observations use their largest value")
    flag.index = flag.index.astype(str)
    return CaseOutcome(flag.astype(bool), definition, assumptions, list(obs.warnings))


# KPI types whose value depends only on event times, so a simulated log can be
# measured with the same definitions (Phase 5, core.simulation).
TIME_BASED_KPI_TYPES = ("duration_between", "activity_duration", "waiting_before", "sla_compliance")


def kpi_values_by_case_group(
    events: pd.DataFrame, kpi: KpiDefinition, case_group: pd.Series
) -> dict[str, float | None]:
    """Value of one time-based KPI for each group of cases, in one pass.

    ``case_group`` maps case_id -> group name (e.g. a simulation replication).
    Uses the same observations and reducer as ``calculate_kpi``.
    """
    if kpi.type not in TIME_BASED_KPI_TYPES:
        raise ValueError(f"KPI type {kpi.type!r} is not time based")
    df = ordered(events)
    df[el.CASE_ID] = df[el.CASE_ID].astype(str)
    obs = _observe(df, kpi, None)
    reduce = _reducer(obs, kpi, 0.0)
    f = obs.frame
    key = f[el.CASE_ID].map(case_group)
    return {str(name): r3(reduce(part)) for name, part in f.groupby(key)}
