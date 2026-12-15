"""Anomaly detection and conformance checking on hand-checkable logs."""

import pandas as pd
from pydantic import TypeAdapter

from core import event_log as el
from core.anomaly_detection import detect_anomalies
from core.config.analytics_config import BusinessRule, ReferenceModel
from core.conformance import check_conformance

T0 = pd.Timestamp("2026-01-05T00:00Z")


def _log(rows):
    """rows: (case, activity, start hour, end hour or None, resource or None)."""
    return pd.DataFrame(
        [
            (
                c,
                a,
                T0 + pd.Timedelta(hours=s),
                pd.NaT if e is None else T0 + pd.Timedelta(hours=e),
                r,
            )
            for c, a, s, e, r in rows
        ],
        columns=[el.CASE_ID, el.ACTIVITY, el.TIMESTAMP, el.END_TIME, el.RESOURCE],
    )


# docs/Glossary.md: cycle times 20, 22, 24, 25, 26, 28, 30, 72 h.
CYCLES = dict(zip("ABCDEFGH", [20, 22, 24, 25, 26, 28, 30, 72], strict=True))
CYCLE_LOG = _log(
    [row for cid, h in CYCLES.items() for row in ((cid, "S", 0, 0, None), (cid, "F", h, h, None))]
)


def test_cycle_time_iqr_matches_glossary() -> None:
    r = detect_anomalies(CYCLE_LOG, methods=["cycle_time_iqr"])
    stats = r.value["statistics"]["cycle_time_iqr"]
    # pandas linear quantiles: Q1 23.5, Q3 28.5, upper fence 36, extreme 43.5
    assert (stats["q1_hours"], stats["q3_hours"]) == (23.5, 28.5)
    assert stats["upper_fence_hours"] == 36.0
    assert stats["extreme_fence_hours"] == 43.5
    assert r.value["affected_case_ids"] == ["H"]
    only = r.value["anomalies"][0]
    assert (only["type"], only["severity"], only["value"]) == ("long_cycle_time", "high", 72.0)
    assert r.evidence_case_ids == ["H"]


def test_k_changes_the_fence() -> None:
    r = detect_anomalies(CYCLE_LOG, methods=["cycle_time_iqr"], k=10)
    assert r.value["affected_cases"] == 0


def test_repeated_activity() -> None:
    rows = [(c, "S", 0, 0, None) for c in "ABCDE"]
    rows += [(c, "P", 1, 1, None) for c in "ABCDE"]
    rows += [("E", "P", 2, 2, None), ("E", "P", 3, 3, None)]  # E picks 3 times
    rows += [("D", "P", 2, 2, None)]  # D picks twice
    r = detect_anomalies(_log(rows), methods=["loops"])
    # counts of P per case: 1,1,1,2,3 -> Q1 1, Q3 2, fence 3.5: nothing above it
    assert r.value["affected_cases"] == 0
    rows += [(c, "P2", 5, 5, None) for c in "ABCDEFGH"]
    rows += [("F", "S", 0, 0, None), ("G", "S", 0, 0, None), ("H", "S", 0, 0, None)]
    rows += [("H", "P2", 6, 6, None)]  # P2: 1 x 7 cases, 2 in H -> fence max(1, 1) = 1
    r = detect_anomalies(_log(rows), methods=["loops"])
    found = r.value["anomalies"]
    assert [(a["case_id"], a["activity"], a["value"]) for a in found] == [("H", "P2", 2)]
    assert found[0]["severity"] == "low"
    assert r.value["statistics"]["loops"]["P2"] == {"normal_max": 1.0, "cases": 1}


RULES = TypeAdapter(list[BusinessRule]).validate_python(
    [
        {"id": "b_before_c", "name": "B before C", "type": "must_precede", "first": "B",
         "then": "C", "severity": "high"},
        {"id": "no_x_d", "name": "not X and D", "type": "must_not_cooccur",
         "activities": ["X", "D"]},
        {"id": "d_once", "name": "D once", "type": "max_occurrences", "activity": "D", "max": 1,
         "severity": "low"},
        {"id": "four_eyes", "name": "A and B by different people",
         "type": "segregation_of_duties", "activities": ["A", "B"]},
        {"id": "fast", "name": "A to D within 2h", "type": "max_duration", "from": "A",
         "to": "D", "max_duration": "2h"},
    ]
)  # fmt: skip
MODEL = ReferenceModel(happy_path=["A", "B", "C", "D"])
CONF_LOG = _log(
    [
        ("c1", "A", 0, 0, "ann"),
        ("c1", "B", 1, 1, "ann"),  # same person did A and B
        ("c1", "C", 2, 2, None),
        ("c1", "D", 3, 3, None),  # A -> D takes 3 h
        ("c2", "A", 0, 0, "ann"),
        ("c2", "C", 0.5, 0.5, None),
        ("c2", "B", 1, 1, "bob"),  # C before B
        ("c2", "D", 1.5, 1.5, None),
        ("c3", "A", 0, 0, "ann"),
        ("c3", "C", 0.5, 0.5, None),  # no B at all
        ("c3", "D", 1, 1, None),
        ("c4", "A", 0, 0, "ann"),
        ("c4", "B", 0.2, 0.2, "bob"),
        ("c4", "X", 0.4, 0.4, None),
        ("c4", "D", 0.6, 0.6, None),
        ("c4", "D", 0.8, 0.8, None),
        ("c5", "A", 0, 0, "ann"),
        ("c5", "B", 0.5, 0.5, "bob"),
        ("c5", "C", 1, 1, None),
        ("c5", "D", 1.5, 1.5, None),  # fully conforming
    ]
)


def test_business_rules() -> None:
    r = check_conformance(CONF_LOG, RULES)
    by_id = {x["rule_id"]: x for x in r.value["rules"]}
    assert by_id["b_before_c"]["case_ids"] == ["c2", "c3"]
    reasons = {e["case_id"]: e["reason"] for e in by_id["b_before_c"]["examples"]}
    assert "before" in reasons["c2"] and "without" in reasons["c3"]
    assert by_id["no_x_d"]["case_ids"] == ["c4"]
    assert by_id["d_once"]["case_ids"] == ["c4"]
    assert by_id["four_eyes"]["case_ids"] == ["c1"]
    assert by_id["fast"]["case_ids"] == ["c1"]
    assert by_id["b_before_c"]["violation_rate"] == 0.4
    assert r.value["cases_violating_rules"] == 4
    # high severity first
    assert r.value["rules"][0]["rule_id"] == "b_before_c"
    assert r.value["rules"][-1]["rule_id"] == "d_once"
    assert r.evidence_case_ids[:2] == ["c2", "c3"]


def test_rule_filter_and_missing_resource() -> None:
    r = check_conformance(CONF_LOG, RULES, rule_ids=["fast", "nope"])
    assert [x["rule_id"] for x in r.value["rules"]] == ["fast"]
    assert any("nope" in w for w in r.warnings)
    no_res = check_conformance(CONF_LOG.drop(columns=[el.RESOURCE]), RULES, rule_ids=["four_eyes"])
    assert no_res.value["rules"][0]["checked"] is False
    assert no_res.warnings


def test_reference_model_deviations() -> None:
    r = check_conformance(CONF_LOG, [], MODEL)
    m = r.value["reference_model"]
    assert m["conforming_cases"] == 2  # c1 (follows the path; rules are separate) and c5
    assert m["conformance_rate"] == 0.4
    assert m["deviations_by_type"] == {
        "wrong_order": 1,  # c2: B after C
        "skipped_step": 2,  # c3 skips B, c4 skips C
        "unexpected_activity": 1,  # c4: X
        "repeated_step": 1,  # c4: D twice
    }
    assert not {"c1", "c5"} & set(m["examples_case_ids"])
    assert m["examples_case_ids"][0] == "c4"  # most deviations first


def test_early_stop_is_not_a_skip() -> None:
    log = _log([("s", "A", 0, 0, None), ("s", "B", 1, 1, None), ("s", "Z", 2, 2, None)])
    m = check_conformance(log, [], MODEL).value["reference_model"]
    assert m["deviations_by_type"] == {"unexpected_activity": 1}
