"""Inductive Miner via PM4Py: a sound process model (process tree / Petri net)."""

from __future__ import annotations

import pandas as pd

from core import event_log as el
from core.analysis_result import AnalysisResult
from core.process_discovery._common import ordered, period


def to_pm4py_dataframe(events: pd.DataFrame) -> pd.DataFrame:
    """Standard event log -> DataFrame in PM4Py's column convention."""
    import pm4py

    df = ordered(events)
    out = pd.DataFrame(
        {
            "case:concept:name": df[el.CASE_ID].astype(str),
            "concept:name": df[el.ACTIVITY].astype(str),
            "time:timestamp": df[el.TIMESTAMP],
        }
    )
    if el.RESOURCE in df.columns:
        out["org:resource"] = df[el.RESOURCE].astype("string")
    return pm4py.format_dataframe(
        out,
        case_id="case:concept:name",
        activity_key="concept:name",
        timestamp_key="time:timestamp",
    )


def discover_inductive_model(
    events: pd.DataFrame, *, noise_threshold: float = 0.0
) -> AnalysisResult:
    if not 0.0 <= noise_threshold <= 1.0:
        raise ValueError("noise_threshold must be between 0 and 1")
    import pm4py

    log = to_pm4py_dataframe(events)
    tree = pm4py.discover_process_tree_inductive(log, noise_threshold=noise_threshold)
    net, initial, final = pm4py.convert_to_petri_net(tree)
    fitness = pm4py.fitness_token_based_replay(log, net, initial, final)
    df = ordered(events)
    return AnalysisResult(
        value={
            "process_tree": str(tree),
            "petri_net": {
                "places": len(net.places),
                "transitions": len(net.transitions),
                "visible_transitions": sum(1 for t in net.transitions if t.label is not None),
                "arcs": len(net.arcs),
            },
            "token_replay_fitness": round(float(fitness["log_fitness"]), 4),
        },
        method=f"PM4Py Inductive Miner (noise_threshold={noise_threshold}) + token-based replay",
        n_cases=int(df[el.CASE_ID].nunique()),
        period=period(df),
        filters={"noise_threshold": noise_threshold},
        assumptions=["each event is treated as an activity instance (no lifecycle pairing)"],
        warnings=[],
        evidence_case_ids=[],
    )
