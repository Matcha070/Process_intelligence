"""Variant analysis: group cases by their exact activity sequence."""

from __future__ import annotations

import pandas as pd

from core import event_log as el
from core.analysis_result import MAX_EVIDENCE_CASES, AnalysisResult
from core.process_discovery._common import hours, ordered, period, r3

METHOD = "variant = exact ordered activity sequence of a case; cases grouped by variant"
EXAMPLES_PER_VARIANT = 3


def analyze_variants(events: pd.DataFrame, *, top_n: int | None = 20) -> AnalysisResult:
    """Variants sorted by number of cases (ties: shorter sequence first, then name)."""
    df = ordered(events)
    end = df[el.END_TIME].fillna(df[el.TIMESTAMP])
    g = df.assign(_end=end).groupby(el.CASE_ID, sort=False)
    cases = pd.DataFrame(
        {
            "sequence": g[el.ACTIVITY].agg(tuple),
            "duration_hours": hours(g["_end"].max() - g[el.TIMESTAMP].min()),
        }
    )
    n_cases = len(cases)
    grouped = cases.groupby("sequence", sort=False)
    table = pd.DataFrame(
        {
            "n_cases": grouped.size(),
            "mean_duration_hours": grouped["duration_hours"].mean(),
            "median_duration_hours": grouped["duration_hours"].median(),
        }
    ).reset_index()
    table["_len"] = table["sequence"].map(len)
    table["_name"] = table["sequence"].map(" > ".join)
    table = table.sort_values(
        ["n_cases", "_len", "_name"], ascending=[False, True, True], kind="stable"
    ).reset_index(drop=True)

    shown = table if top_n is None else table.head(top_n)
    examples = {
        seq: ids.index[:EXAMPLES_PER_VARIANT].astype(str).tolist()
        for seq, ids in cases.groupby("sequence", sort=False)
    }
    variants = [
        {
            "rank": i + 1,
            "activities": list(row.sequence),
            "n_cases": int(row.n_cases),
            "case_share": round(row.n_cases / n_cases, 4) if n_cases else 0.0,
            "mean_duration_hours": r3(row.mean_duration_hours),
            "median_duration_hours": r3(row.median_duration_hours),
            "example_case_ids": examples[row.sequence],
        }
        for i, row in enumerate(shown.itertuples())
    ]
    covered = int(shown["n_cases"].sum())
    evidence = variants[0]["example_case_ids"] if variants else []
    return AnalysisResult(
        value={
            "total_variants": int(len(table)),
            "variants": variants,
            "cases_covered_by_shown": covered,
        },
        method=METHOD,
        n_cases=n_cases,
        period=period(df),
        filters={"top_n": top_n},
        assumptions=[
            "case duration = last event end (or start) - first event start",
            "events with the same timestamp keep file order",
        ],
        warnings=[],
        evidence_case_ids=evidence[:MAX_EVIDENCE_CASES],
    )
