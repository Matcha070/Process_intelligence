"""Root-cause functions on a log small enough to check by hand.

40 cases A -> B (-> F for problem cases). seg: cases 0-19 = "x", 20-39 = "y".
Problem cases (have F): 10 of the x cases, 2 of the y cases.
So the problem rate is 50% for x vs 10% for y (rate ratio 5).
Cycle time: x cases take 4 h, y cases take 1 h. ``noise`` is unrelated (alternating).
"""

import pandas as pd
import pytest
from pydantic import TypeAdapter

from core import event_log as el
from core.analytics.kpi import case_outcomes
from core.config.analytics_config import KpiDefinition
from core.root_cause import analyze_candidate_factors, compare_case_groups

T0 = pd.Timestamp("2026-01-05T09:00:00Z")


def _log() -> tuple[pd.DataFrame, pd.DataFrame]:
    rows, attrs = [], []
    for i in range(40):
        cid = f"C{i:02d}"
        seg = "x" if i < 20 else "y"
        hours = 4 if seg == "x" else 1
        problem = (seg == "x" and i < 10) or (seg == "y" and i < 22)
        start = T0 + pd.Timedelta(days=i)
        rows.append((cid, "A", start, start))
        end = start + pd.Timedelta(hours=hours)
        rows.append((cid, "B", end, end))
        if problem:
            rows.append((cid, "F", end + pd.Timedelta(minutes=1), end + pd.Timedelta(minutes=1)))
        attrs.append({"case_id": cid, "seg": seg, "noise": "p" if i % 2 else "q"})
    log = pd.DataFrame(rows, columns=[el.CASE_ID, el.ACTIVITY, el.TIMESTAMP, el.END_TIME])
    return log, pd.DataFrame(attrs).set_index("case_id")


def _kpi(data: dict):
    return TypeAdapter(KpiDefinition).validate_python(data)


def test_case_outcomes_rate_kpi() -> None:
    log, _ = _log()
    out = case_outcomes(log, _kpi({"id": "f", "name": "F", "type": "case_rate_with_activity",
                                   "activity": "F", "unit": "percent"}))  # fmt: skip
    assert out.flag.sum() == 12 and len(out.flag) == 40
    assert out.flag["C00"] and not out.flag["C10"] and out.flag["C21"]


def test_case_outcomes_duration_uses_target_or_quantile() -> None:
    log, _ = _log()
    with_target = _kpi({"id": "d", "name": "D", "type": "duration_between", "from": "A",
                        "to": "B", "unit": "minutes", "target": 120,
                        "direction": "lower_is_better"})  # fmt: skip
    out = case_outcomes(log, with_target)
    assert out.flag.sum() == 20  # the 4 h cases are above 120 minutes
    no_target = _kpi({"id": "d", "name": "D", "type": "duration_between", "from": "A",
                      "to": "B"})  # fmt: skip
    out = case_outcomes(log, no_target)
    assert out.flag.sum() == 0  # p75 = 4 h, nothing is strictly above it
    assert any("top 25%" in a for a in out.assumptions)


def test_candidate_factors_rank_and_rates() -> None:
    log, attrs = _log()
    flag = log.groupby(el.CASE_ID)[el.ACTIVITY].agg(lambda s: "F" in set(s))
    r = analyze_candidate_factors(flag, attrs, outcome_definition="has F")
    assert r.n_cases == 40
    assert r.value["n_problem_cases"] == 12
    assert r.value["problem_rate_pct"] == 30.0
    top = r.value["factors"][0]
    assert top["attribute"] == "seg" and top["significant"]
    x = top["top_values"][0]
    assert x == {"value": "x", "n_cases": 20, "n_problem_cases": 10, "problem_rate_pct": 50.0,
                 "rest_problem_rate_pct": 10.0, "rate_ratio": 5.0}  # fmt: skip
    noise = next(f for f in r.value["factors"] if f["attribute"] == "noise")
    assert not noise["significant"]
    assert set(r.evidence_case_ids) <= {f"C{i:02d}" for i in range(10)}
    assert any("not cause" in a for a in r.assumptions)


def test_candidate_factors_all_same_outcome() -> None:
    _, attrs = _log()
    flag = pd.Series(False, index=attrs.index)
    r = analyze_candidate_factors(flag, attrs)
    assert r.value["factors"] == []
    assert any("same outcome" in w for w in r.warnings)


def test_compare_case_groups() -> None:
    log, attrs = _log()
    r = compare_case_groups(log, attrs, {"seg": "x"})
    assert r.value["group_a"]["n_cases"] == 20 and r.value["group_b"]["n_cases"] == 20
    cycle = r.value["metrics"]["cycle_hours"]
    # x: 4 h (+1 min for the 10 F cases) ; y: 1 h (+1 min for 2 cases)
    assert cycle["a"]["median"] == pytest.approx(4.008, abs=0.01)
    assert cycle["b"]["median"] == pytest.approx(1.0, abs=0.01)
    assert cycle["p_value"] < 0.05
    unknown = compare_case_groups(log, attrs, {"nope": "x"})
    assert unknown.value["group_a"]["n_cases"] == 0
    assert any("not found" in w for w in unknown.warnings)
