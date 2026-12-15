"""Basic anomaly detection (Plan.md Phase 3).

1. Cycle time: Tukey fences on case cycle time. A case is anomalous when its
   cycle time is above Q3 + k * IQR (k = 1.5 by default; above Q3 + 3 * IQR is
   "high" severity). Quantiles use pandas' linear interpolation.
2. Loops: for each activity, how many times it occurs in a case that has it.
   A case is anomalous when an activity repeats more often than the upper
   fence of that activity's own repeat counts (and more than once).
"""

from __future__ import annotations

from typing import Literal

import pandas as pd

from core import event_log as el
from core.analysis_result import MAX_EVIDENCE_CASES, AnalysisResult
from core.analytics.timing import CYCLE_HOURS, TIME_ASSUMPTIONS, case_table
from core.process_discovery._common import ordered, period, r3

Method = Literal["cycle_time_iqr", "loops"]
ALL_METHODS: tuple[Method, ...] = ("cycle_time_iqr", "loops")
_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _fences(values: pd.Series, k: float) -> tuple[float, float, float, float]:
    q1, q3 = float(values.quantile(0.25)), float(values.quantile(0.75))
    iqr = q3 - q1
    return q1, q3, q3 + k * iqr, q3 + 3 * iqr


def detect_anomalies(
    events: pd.DataFrame,
    *,
    methods: tuple[Method, ...] | list[Method] = ALL_METHODS,
    k: float = 1.5,
) -> AnalysisResult:
    df = ordered(events)
    df[el.CASE_ID] = df[el.CASE_ID].astype(str)
    cases = case_table(df)
    n_cases = len(cases)
    found: list[dict] = []
    stats: dict[str, dict] = {}
    assumptions: list[str] = []

    if "cycle_time_iqr" in methods and n_cases:
        cycle = cases[CYCLE_HOURS]
        q1, q3, upper, extreme = _fences(cycle, k)
        median = float(cycle.median())
        stats["cycle_time_iqr"] = {
            "q1_hours": r3(q1),
            "q3_hours": r3(q3),
            "median_hours": r3(median),
            "upper_fence_hours": r3(upper),
            "extreme_fence_hours": r3(extreme),
            "k": k,
        }
        for cid, hours in cycle[cycle > upper].items():
            times = hours / median if median else None
            found.append(
                {
                    "case_id": str(cid),
                    "type": "long_cycle_time",
                    "severity": "high" if hours > extreme else "medium",
                    "value": r3(hours),
                    "threshold": r3(upper),
                    "reason": (
                        f"cycle time {r3(hours)} h > upper fence {r3(upper)} h"
                        + (f" ({r3(times)}x the median)" if times else "")
                    ),
                }
            )
        assumptions += [
            TIME_ASSUMPTIONS[0],
            f"long cycle time = above Q3 + {k} x IQR; above Q3 + 3 x IQR is high severity",
            "quantiles use linear interpolation (pandas.quantile)",
        ]

    if "loops" in methods and n_cases:
        counts = df.groupby([el.ACTIVITY, el.CASE_ID]).size().rename("n").reset_index()
        loop_stats = {}
        for act, part in counts.groupby(el.ACTIVITY):
            _, q3, upper, _ = _fences(part["n"], k)
            limit = max(1.0, upper)
            over = part[part["n"] > limit]
            if over.empty:
                continue
            loop_stats[str(act)] = {"normal_max": r3(limit), "cases": len(over)}
            for row in over.itertuples():
                found.append(
                    {
                        "case_id": str(row.case_id),
                        "type": "repeated_activity",
                        "severity": "medium" if row.n > limit + 1 else "low",
                        "value": int(row.n),
                        "threshold": r3(limit),
                        "activity": str(act),
                        "reason": (
                            f"'{act}' occurs {int(row.n)} times (usually at most {r3(limit)})"
                        ),
                    }
                )
        stats["loops"] = loop_stats
        assumptions.append(
            f"repeated activity = count per case above Q3 + {k} x IQR of that activity's "
            "counts, and above 1"
        )

    found.sort(key=lambda a: (_SEVERITY_ORDER[a["severity"]], -(a["value"] or 0)))
    affected = list(dict.fromkeys(a["case_id"] for a in found))
    by_type: dict[str, int] = {}
    for a in found:
        by_type[a["type"]] = by_type.get(a["type"], 0) + 1
    return AnalysisResult(
        value={
            "anomalies": found,
            "affected_cases": len(affected),
            "affected_case_ids": affected,
            "by_type": by_type,
            "statistics": stats,
        },
        method="Tukey IQR fences on case cycle time and per-activity repeat counts",
        n_cases=n_cases,
        period=period(df),
        filters={"methods": list(methods), "k": k},
        assumptions=assumptions + ["an anomaly is unusual, not necessarily wrong"],
        warnings=[],
        evidence_case_ids=affected[:MAX_EVIDENCE_CASES],
    )
