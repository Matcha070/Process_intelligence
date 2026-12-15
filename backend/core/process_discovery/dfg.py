"""Directly-Follows Graph (DFG) computed with pandas.

Plan.md suggests starting with a hand-written DFG before PM4Py; this keeps the
numbers simple to verify by hand and adds waiting time per transition.
"""

from __future__ import annotations

import pandas as pd

from core import event_log as el
from core.analysis_result import MAX_EVIDENCE_CASES, AnalysisResult
from core.process_discovery._common import hours, ordered, period, r3

METHOD = "directly-follows graph: count of a -> b where b is the next event of the same case"


def discover_dfg(
    events: pd.DataFrame,
    *,
    min_edge_frequency: int = 1,
    min_activity_frequency: int = 1,
) -> AnalysisResult:
    """Nodes (activities) and edges (directly-follows pairs) with counts and waits.

    Wait on an edge a -> b = start(b) - end(a), or start(b) - start(a) when a has
    no end time. Negative waits (overlapping events) count as 0.
    """
    df = ordered(events)
    n_cases = int(df[el.CASE_ID].nunique())
    has_end = bool(df[el.END_TIME].notna().any())

    nodes_df = df.groupby(el.ACTIVITY).agg(
        frequency=(el.CASE_ID, "size"), case_count=(el.CASE_ID, "nunique")
    )
    if has_end:
        dur = hours(df[el.END_TIME] - df[el.TIMESTAMP])
        nodes_df["median_duration_hours"] = dur.groupby(df[el.ACTIVITY]).median()

    nxt = df.groupby(el.CASE_ID, sort=False).shift(-1)
    pairs = pd.DataFrame(
        {
            el.CASE_ID: df[el.CASE_ID],
            "source": df[el.ACTIVITY],
            "target": nxt[el.ACTIVITY],
            "wait": hours(nxt[el.TIMESTAMP] - df[el.END_TIME].fillna(df[el.TIMESTAMP])).clip(
                lower=0
            ),
        }
    ).dropna(subset=["target"])
    edges_df = pairs.groupby(["source", "target"]).agg(
        frequency=("wait", "size"),
        case_count=(el.CASE_ID, "nunique"),
        mean_wait_hours=("wait", "mean"),
        median_wait_hours=("wait", "median"),
        p90_wait_hours=("wait", lambda s: s.quantile(0.9)),
    )

    firsts = df.groupby(el.CASE_ID, sort=False)[el.ACTIVITY].first().value_counts()
    lasts = df.groupby(el.CASE_ID, sort=False)[el.ACTIVITY].last().value_counts()

    kept = set(nodes_df.index[nodes_df["frequency"] >= min_activity_frequency])
    nodes = [
        {
            "activity": str(act),
            "frequency": int(row.frequency),
            "case_count": int(row.case_count),
            "median_duration_hours": r3(row.median_duration_hours) if has_end else None,
            "start_count": int(firsts.get(act, 0)),
            "end_count": int(lasts.get(act, 0)),
        }
        for act, row in nodes_df.sort_values("frequency", ascending=False).iterrows()
        if act in kept
    ]
    edges = [
        {
            "source": str(src),
            "target": str(tgt),
            "frequency": int(row.frequency),
            "case_count": int(row.case_count),
            "mean_wait_hours": r3(row.mean_wait_hours),
            "median_wait_hours": r3(row.median_wait_hours),
            "p90_wait_hours": r3(row.p90_wait_hours),
        }
        for (src, tgt), row in edges_df.sort_values("frequency", ascending=False).iterrows()
        if row.frequency >= min_edge_frequency and src in kept and tgt in kept
    ]

    evidence: list[str] = []
    if edges:
        slowest = max(edges, key=lambda e: e["median_wait_hours"] or 0)
        on_edge = pairs[(pairs.source == slowest["source"]) & (pairs.target == slowest["target"])]
        evidence = (
            on_edge.sort_values("wait", ascending=False)[el.CASE_ID]
            .drop_duplicates()
            .head(MAX_EVIDENCE_CASES)
            .astype(str)
            .tolist()
        )

    assumptions = [
        "wait time = start(next event) - end(previous event); start(previous) if no end time",
        "overlapping events (negative wait) are counted as 0 wait",
        "evidence_case_ids = slowest cases on the edge with the highest median wait",
    ]
    warnings = [] if has_end else ["no event end times: waits include processing time"]
    return AnalysisResult(
        value={
            "nodes": nodes,
            "edges": edges,
            "total_activities": int(nodes_df.shape[0]),
            "total_edges": int(edges_df.shape[0]),
        },
        method=METHOD,
        n_cases=n_cases,
        period=period(df),
        filters={
            "min_edge_frequency": min_edge_frequency,
            "min_activity_frequency": min_activity_frequency,
        },
        assumptions=assumptions,
        warnings=warnings,
        evidence_case_ids=evidence,
    )
