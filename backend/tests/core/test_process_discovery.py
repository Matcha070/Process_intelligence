"""DFG, variants and Inductive Miner on a log small enough to check by hand.

Case 1: A(10:00-10:30) -> B(11:00-11:10) -> C(13:10)
Case 2: A(10:00-10:30) -> B(12:30-12:40) -> C(12:40)
Case 3: A(09:00) -> C(10:00)
"""

import pandas as pd
import pytest

from core import event_log as el
from core.process_discovery import analyze_variants, discover_dfg, discover_inductive_model


def _ts(s: str | None) -> pd.Timestamp:
    return pd.Timestamp(f"2026-01-01T{s}Z") if isinstance(s, str) else pd.NaT


LOG = pd.DataFrame(
    [
        ("1", "A", "10:00", "10:30"),
        ("1", "B", "11:00", "11:10"),
        ("1", "C", "13:10", None),
        ("2", "A", "10:00", "10:30"),
        ("2", "B", "12:30", "12:40"),
        ("2", "C", "12:40", None),
        ("3", "A", "09:00", None),
        ("3", "C", "10:00", None),
    ],
    columns=[el.CASE_ID, el.ACTIVITY, el.TIMESTAMP, el.END_TIME],
)
LOG[el.TIMESTAMP] = LOG[el.TIMESTAMP].map(_ts)
LOG[el.END_TIME] = LOG[el.END_TIME].map(_ts)


def _edge(result, src, tgt):
    return next(e for e in result.value["edges"] if (e["source"], e["target"]) == (src, tgt))


def test_dfg_counts_and_waits() -> None:
    r = discover_dfg(LOG)
    assert r.n_cases == 3
    assert r.value["total_edges"] == 3
    ab = _edge(r, "A", "B")
    assert ab["frequency"] == 2
    # waits: 0.5h and 2h
    assert ab["mean_wait_hours"] == 1.25
    assert ab["median_wait_hours"] == 1.25
    bc = _edge(r, "B", "C")
    assert (bc["frequency"], bc["median_wait_hours"]) == (2, 1.0)  # 2h and 0h
    ac = _edge(r, "A", "C")
    assert (ac["frequency"], ac["median_wait_hours"]) == (1, 1.0)  # no end: start-start
    nodes = {n["activity"]: n for n in r.value["nodes"]}
    assert nodes["A"]["frequency"] == 3
    assert nodes["A"]["start_count"] == 3
    assert nodes["C"]["end_count"] == 3
    assert nodes["A"]["median_duration_hours"] == 0.5
    # slowest median edge is A->B (1.25h); slowest case on it first
    assert r.evidence_case_ids == ["2", "1"]
    assert r.assumptions


def test_dfg_frequency_filters() -> None:
    r = discover_dfg(LOG, min_edge_frequency=2)
    assert {(e["source"], e["target"]) for e in r.value["edges"]} == {("A", "B"), ("B", "C")}
    r = discover_dfg(LOG, min_activity_frequency=3)
    assert {n["activity"] for n in r.value["nodes"]} == {"A", "C"}
    assert {(e["source"], e["target"]) for e in r.value["edges"]} == {("A", "C")}


def test_dfg_warns_without_end_times() -> None:
    r = discover_dfg(LOG.drop(columns=[el.END_TIME]))
    assert r.warnings
    assert _edge(r, "A", "B")["median_wait_hours"] == 1.75  # 1h and 2.5h


def test_variants() -> None:
    r = analyze_variants(LOG)
    v = r.value["variants"]
    assert r.value["total_variants"] == 2
    assert v[0]["activities"] == ["A", "B", "C"]
    assert v[0]["n_cases"] == 2
    assert v[0]["case_share"] == pytest.approx(0.6667)
    # case 1: 10:00 -> 13:10 = 3.1667h, case 2: 10:00 -> 12:40 = 2.6667h
    assert v[0]["mean_duration_hours"] == pytest.approx(2.917, abs=1e-3)
    assert v[0]["example_case_ids"] == ["1", "2"]
    assert v[1] == {
        "rank": 2,
        "activities": ["A", "C"],
        "n_cases": 1,
        "case_share": 0.3333,
        "mean_duration_hours": 1.0,
        "median_duration_hours": 1.0,
        "example_case_ids": ["3"],
    }


def test_variants_top_n() -> None:
    r = analyze_variants(LOG, top_n=1)
    assert len(r.value["variants"]) == 1
    assert r.value["cases_covered_by_shown"] == 2


def test_inductive_miner_fits_log() -> None:
    r = discover_inductive_model(LOG)
    assert r.value["petri_net"]["visible_transitions"] == 3
    assert r.value["token_replay_fitness"] == 1.0
    assert "'A'" in r.value["process_tree"]


def test_missing_columns_rejected() -> None:
    with pytest.raises(ValueError, match="missing"):
        discover_dfg(LOG.drop(columns=[el.ACTIVITY]))
