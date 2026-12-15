"""Bottleneck detection: transitions and activities where cases wait longest.

Rule (Plan.md Phase 3): rank directly-follows transitions by median waiting
time; flag those above a threshold. Optionally split the top ones by a case
attribute so the user can see which segment waits longest (association only).

A transition can be normal overall but slow for one segment (one warehouse,
one branch). ``segment_hotspots`` scans every categorical case attribute and
lists (transition, attribute = value) pairs whose median wait is at least
``min_ratio`` times the median of the other cases on the same transition.
These are associations to investigate, not causes (rule R5).
"""

from __future__ import annotations

import math

import pandas as pd

from core import event_log as el
from core.analysis_result import MAX_EVIDENCE_CASES, AnalysisResult
from core.analytics.timing import TIME_ASSUMPTIONS, has_end_times, transitions
from core.process_discovery._common import ordered, period, r3

MAX_SEGMENT_VALUES = 30
MIN_HOTSPOT_EXCESS_HOURS = 0.25
METHOD = "rank directly-follows transitions by median waiting time (start(b) - end(a))"


def _summary(waits: pd.DataFrame) -> pd.DataFrame:
    return waits.groupby(["source", "target"]).agg(
        frequency=("wait_hours", "size"),
        case_count=(el.CASE_ID, "nunique"),
        median_wait_hours=("wait_hours", "median"),
        mean_wait_hours=("wait_hours", "mean"),
        p90_wait_hours=("wait_hours", lambda s: s.quantile(0.9)),
        total_wait_hours=("wait_hours", "sum"),
    )


def identify_bottlenecks(
    events: pd.DataFrame,
    *,
    top_n: int = 5,
    min_cases: int | None = None,
    threshold_hours: float | None = None,
    case_attributes: pd.DataFrame | None = None,
    segment_by: str | None = None,
    min_ratio: float = 2.0,
) -> AnalysisResult:
    """Top transitions by median wait, plus the wait before each activity.

    ``min_cases`` ignores rare transitions (default: 5% of cases, at least 3).
    ``threshold_hours`` marks a transition as a bottleneck when its median wait
    exceeds it; by default the threshold is 2 x the median wait of all
    transitions in the log.
    """
    df = ordered(events)
    df[el.CASE_ID] = df[el.CASE_ID].astype(str)
    n_cases = int(df[el.CASE_ID].nunique())
    if min_cases is None:
        min_cases = max(3, math.ceil(0.05 * n_cases))
    tr = transitions(df)

    overall_median = float(tr["wait_hours"].median()) if len(tr) else float("nan")
    threshold = threshold_hours if threshold_hours is not None else 2 * overall_median
    summary = _summary(tr)
    summary = summary[summary["case_count"] >= min_cases].sort_values(
        "median_wait_hours", ascending=False
    )

    attrs = None
    if case_attributes is not None and segment_by:
        attrs = case_attributes.copy()
        attrs.index = attrs.index.astype(str)

    rows = []
    for rank, ((src, tgt), s) in enumerate(summary.head(top_n).iterrows(), start=1):
        on_edge = tr[(tr["source"] == src) & (tr["target"] == tgt)]
        slowest = (
            on_edge.sort_values("wait_hours", ascending=False)[el.CASE_ID]
            .drop_duplicates()
            .head(MAX_EVIDENCE_CASES)
            .tolist()
        )
        row = {
            "rank": rank,
            "source": str(src),
            "target": str(tgt),
            "frequency": int(s.frequency),
            "case_count": int(s.case_count),
            "median_wait_hours": r3(s.median_wait_hours),
            "mean_wait_hours": r3(s.mean_wait_hours),
            "p90_wait_hours": r3(s.p90_wait_hours),
            "total_wait_hours": r3(s.total_wait_hours),
            "is_bottleneck": bool(s.median_wait_hours > threshold),
            "evidence_case_ids": slowest,
        }
        if attrs is not None:
            row["segments"] = _segments(on_edge, attrs, segment_by, s.median_wait_hours)
        rows.append(row)

    before = tr.groupby("target").agg(
        frequency=("wait_hours", "size"),
        case_count=(el.CASE_ID, "nunique"),
        median_wait_hours=("wait_hours", "median"),
        total_wait_hours=("wait_hours", "sum"),
    )
    before = before[before["case_count"] >= min_cases].sort_values(
        "median_wait_hours", ascending=False
    )
    by_activity = [
        {
            "activity": str(act),
            "frequency": int(b.frequency),
            "case_count": int(b.case_count),
            "median_wait_hours": r3(b.median_wait_hours),
            "total_wait_hours": r3(b.total_wait_hours),
        }
        for act, b in before.head(top_n).iterrows()
    ]

    hotspots: list[dict] = []
    if case_attributes is not None:
        all_attrs = case_attributes.copy()
        all_attrs.index = all_attrs.index.astype(str)
        hotspots = _hotspots(tr, summary, all_attrs, min_cases, min_ratio)[:top_n]

    warnings = [] if has_end_times(df) else ["no event end times: waits include processing time"]
    if attrs is not None and segment_by not in attrs.columns:
        warnings.append(f"case attribute '{segment_by}' not found; no segments")
    assumptions = [
        TIME_ASSUMPTIONS[1],
        f"transitions seen in fewer than {min_cases} cases are ignored",
        f"bottleneck = median wait above {r3(threshold)} h"
        + ("" if threshold_hours is not None else " (2 x median wait of all transitions)"),
    ]
    if case_attributes is not None:
        assumptions += [
            f"segment hotspot = segment median wait >= {min_ratio} x the median of the other "
            f"cases on that transition, at least {MIN_HOTSPOT_EXCESS_HOURS} h more, "
            f"and at least {min_cases} cases in the segment",
            "segment differences show association, not cause",
        ]
    return AnalysisResult(
        value={
            "transitions": rows,
            "segment_hotspots": hotspots,
            "waiting_before_activity": by_activity,
            "threshold_hours": r3(threshold),
            "overall_median_wait_hours": r3(overall_median),
        },
        method=METHOD,
        n_cases=n_cases,
        period=period(df),
        filters={
            "top_n": top_n,
            "min_cases": min_cases,
            "threshold_hours": threshold_hours,
            "segment_by": segment_by,
            "min_ratio": min_ratio,
        },
        assumptions=assumptions,
        warnings=warnings,
        evidence_case_ids=rows[0]["evidence_case_ids"] if rows else [],
    )


def _segments(
    on_edge: pd.DataFrame, attrs: pd.DataFrame, column: str | None, overall: float
) -> list[dict]:
    if column is None or column not in attrs.columns:
        return []
    key = on_edge[el.CASE_ID].map(attrs[column]).fillna("(missing)").astype(str)
    out = []
    for name, part in on_edge.groupby(key):
        med = float(part["wait_hours"].median())
        out.append(
            {
                "segment": name,
                "case_count": int(part[el.CASE_ID].nunique()),
                "median_wait_hours": r3(med),
                "ratio_to_overall": r3(med / overall) if overall else None,
            }
        )
    return sorted(out, key=lambda s: -(s["median_wait_hours"] or 0))


def _hotspots(
    tr: pd.DataFrame,
    summary: pd.DataFrame,
    attrs: pd.DataFrame,
    min_cases: int,
    min_ratio: float,
) -> list[dict]:
    columns = [
        c
        for c in attrs.columns
        if not pd.api.types.is_numeric_dtype(attrs[c]) and attrs[c].nunique() <= MAX_SEGMENT_VALUES
    ]
    found = []
    for src, tgt in summary.index:
        on_edge = tr[(tr["source"] == src) & (tr["target"] == tgt)]
        for column in columns:
            key = on_edge[el.CASE_ID].map(attrs[column])
            for value in key.dropna().unique():
                mask = key == value
                seg, rest = on_edge[mask], on_edge[~mask]
                n_seg = int(seg[el.CASE_ID].nunique())
                if n_seg < min_cases or rest.empty:
                    continue
                med_seg = float(seg["wait_hours"].median())
                med_rest = float(rest["wait_hours"].median())
                excess = med_seg - med_rest
                if excess < MIN_HOTSPOT_EXCESS_HOURS or med_seg < min_ratio * med_rest:
                    continue
                found.append(
                    {
                        "source": str(src),
                        "target": str(tgt),
                        "attribute": column,
                        "segment": str(value),
                        "case_count": n_seg,
                        "median_wait_hours": r3(med_seg),
                        "others_median_wait_hours": r3(med_rest),
                        "ratio": r3(med_seg / med_rest) if med_rest > 0 else None,
                        "excess_wait_hours_total": r3(float((seg["wait_hours"] - med_rest).sum())),
                        "evidence_case_ids": seg.sort_values("wait_hours", ascending=False)[
                            el.CASE_ID
                        ]
                        .drop_duplicates()
                        .head(MAX_EVIDENCE_CASES)
                        .tolist(),
                    }
                )
    return sorted(found, key=lambda h: (-(h["ratio"] or float("inf")), h["source"]))
