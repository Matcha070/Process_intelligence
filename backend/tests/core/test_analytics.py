"""KPI engine, timing and bottlenecks on a log small enough to check by hand.

Case 1 is the worked example in docs/Glossary.md (cycle 9 h, processing 55 min,
waiting 485 min).

Case 1 (Mon 2026-01-05): A 09:00-09:00, B 09:05-09:10, C 11:10-11:40, D 13:40-14:00, E 18:00
Case 2 (Mon 2026-01-05): A 10:00-10:00, C 11:00-11:30, C 12:00-12:30, D 14:30-15:00, E 20:00
Case 3 (Mon 2026-01-12): A 09:00-09:00, X 10:00-10:00            (never reaches E)
Case attributes: seg 1=north 2=south 3=north; value 100, 300, 50
"""

import pandas as pd
import pytest
from pydantic import TypeAdapter

from core import event_log as el
from core.analytics import calculate_kpi, case_table, filter_by_case_start, identify_bottlenecks
from core.config.analytics_config import KpiDefinition, parse_duration


def _t(day: str, hm: str) -> pd.Timestamp:
    return pd.Timestamp(f"2026-01-{day}T{hm}:00Z")


ROWS = [
    ("1", "A", "05", "09:00", "09:00"),
    ("1", "B", "05", "09:05", "09:10"),
    ("1", "C", "05", "11:10", "11:40"),
    ("1", "D", "05", "13:40", "14:00"),
    ("1", "E", "05", "18:00", "18:00"),
    ("2", "A", "05", "10:00", "10:00"),
    ("2", "C", "05", "11:00", "11:30"),
    ("2", "C", "05", "12:00", "12:30"),
    ("2", "D", "05", "14:30", "15:00"),
    ("2", "E", "05", "20:00", "20:00"),
    ("3", "A", "12", "09:00", "09:00"),
    ("3", "X", "12", "10:00", "10:00"),
]
LOG = pd.DataFrame(
    [(c, a, _t(d, s), _t(d, e)) for c, a, d, s, e in ROWS],
    columns=[el.CASE_ID, el.ACTIVITY, el.TIMESTAMP, el.END_TIME],
)
ATTRS = pd.DataFrame(
    {"seg": ["north", "south", "north"], "value": [100.0, 300.0, 50.0]},
    index=pd.Index(["1", "2", "3"], name=el.CASE_ID),
)
KPI = TypeAdapter(KpiDefinition)


def kpi(**data):
    return KPI.validate_python({"id": "k", "name": "K", **data})


def test_case_table_matches_glossary_example() -> None:
    t = case_table(LOG)
    assert t.loc["1", "cycle_hours"] == 9.0
    assert round(t.loc["1", "processing_hours"] * 60) == 55
    assert round(t.loc["1", "waiting_hours"] * 60) == 485
    assert t.loc["2", "cycle_hours"] == 10.0
    assert t.loc["3", "last_activity"] == "X"


def test_case_table_without_end_times() -> None:
    t = case_table(LOG.drop(columns=[el.END_TIME]))
    assert t["processing_hours"].isna().all()
    # Without end times, waits are start-to-start: case 1 = 9 h in total.
    assert t.loc["1", "waiting_hours"] == pytest.approx(9.0)  # a sum of float hours


def test_duration_between_excludes_incomplete_by_default() -> None:
    r = calculate_kpi(LOG, kpi(type="duration_between", **{"from": "A"}, to="E"))
    assert r.value["value"] == 9.5  # median of 9 h and 10 h
    assert r.n_cases == 2
    assert r.value["unit"] == "hours"
    assert any("1 cases without 'E'" in w for w in r.warnings)
    assert r.evidence_case_ids[0] == "2"  # slowest first


def test_duration_between_units_aggregates_and_incomplete() -> None:
    minutes = kpi(type="duration_between", **{"from": "A"}, to="E", unit="minutes")
    assert calculate_kpi(LOG, minutes).value["value"] == 570
    with_open = kpi(type="duration_between", **{"from": "A"}, to="E", include_incomplete=True)
    r = calculate_kpi(LOG, with_open)
    assert (r.value["value"], r.n_cases) == (9.0, 3)  # 1, 9, 10 h
    mean = kpi(type="duration_between", **{"from": "A"}, to="E", aggregate="mean", unit="days")
    assert calculate_kpi(LOG, mean).value["value"] == round(9.5 / 24, 3)


def test_status_against_target() -> None:
    base = {"type": "duration_between", "from": "A", "to": "E", "direction": "lower_is_better"}
    assert calculate_kpi(LOG, kpi(**base, target=10)).value["status"] == "on_target"
    assert calculate_kpi(LOG, kpi(**base, target=9)).value["status"] == "off_target"
    warn = kpi(**base, target=9, warning_threshold=10)
    assert calculate_kpi(LOG, warn).value["status"] == "warning"
    assert calculate_kpi(LOG, kpi(type="rework_rate")).value["status"] is None


def test_sla_compliance() -> None:
    r = calculate_kpi(LOG, kpi(type="sla_compliance", **{"from": "A"}, to="E", max_duration="9h"))
    assert r.value["value"] == 50.0  # case 1 = 9 h (within), case 2 = 10 h
    assert r.evidence_case_ids == ["2"]


def test_waiting_before_and_activity_duration() -> None:
    wait_d = calculate_kpi(LOG, kpi(type="waiting_before", activity="D", unit="minutes"))
    assert wait_d.value["value"] == 120  # 2 h in both cases
    wait_c = calculate_kpi(LOG, kpi(type="waiting_before", activity="C"))
    assert wait_c.value["value"] == 1.0  # 2 h, 1 h, 0.5 h
    assert wait_c.value["n_observations"] == 3
    dur = calculate_kpi(LOG, kpi(type="activity_duration", activity="C", unit="minutes"))
    assert dur.value["value"] == 30


def test_rates() -> None:
    cancelled = calculate_kpi(LOG, kpi(type="case_rate_with_activity", activity="X"))
    assert cancelled.value["value"] == 33.333
    assert cancelled.evidence_case_ids == ["3"]
    any_list = kpi(type="case_rate_with_activity", activity=["X", "B"])
    assert calculate_kpi(LOG, any_list).value["value"] == 66.667
    assert calculate_kpi(LOG, kpi(type="rework_rate")).value["value"] == 33.333
    only_d = kpi(type="rework_rate", activities=["D"])
    assert calculate_kpi(LOG, only_d).value["value"] == 0.0


def test_throughput_and_attribute() -> None:
    weekly = calculate_kpi(LOG, kpi(type="throughput", end_activity="E", per="week"))
    # 2 cases closed over 7 days 1 hour (09:00 Jan 5 -> 10:00 Jan 12)
    assert weekly.value["value"] == pytest.approx(2 / (7 + 1 / 24) * 7, abs=1e-3)
    avg = kpi(type="attribute_sum_per_case", attribute="value")
    assert calculate_kpi(LOG, avg, case_attributes=ATTRS).value["value"] == 150.0
    missing = calculate_kpi(LOG, avg)
    assert missing.value["value"] is None and missing.warnings


def test_segments_and_weekly_trend() -> None:
    r = calculate_kpi(
        LOG,
        kpi(type="case_rate_with_activity", activity="X"),
        case_attributes=ATTRS,
        group_by="seg",
        trend="week",
    )
    segs = {s["segment"]: (s["value"], s["n_cases"]) for s in r.value["segments"]}
    assert segs == {"north": (50.0, 2), "south": (0.0, 1)}
    trend = [(t["period_start"], t["value"]) for t in r.value["trend"]]
    assert trend == [("2026-01-05", 0.0), ("2026-01-12", 100.0)]
    assert any("not cause" in a for a in r.assumptions)


def test_trend_uses_local_week() -> None:
    # Sunday 2026-01-11 20:00 UTC is Monday 03:00 in Bangkok: a different week.
    log = pd.DataFrame(
        {
            el.CASE_ID: ["1"],
            el.ACTIVITY: ["A"],
            el.TIMESTAMP: [pd.Timestamp("2026-01-11T20:00Z")],
        }
    )
    k = kpi(type="case_rate_with_activity", activity="A")
    assert calculate_kpi(log, k, trend="week").value["trend"][0]["period_start"] == "2026-01-05"
    local = calculate_kpi(log, k, trend="week", timezone="Asia/Bangkok")
    assert local.value["trend"][0]["period_start"] == "2026-01-12"


def test_filter_by_case_start() -> None:
    kept = filter_by_case_start(LOG, start=_t("10", "00").to_pydatetime())
    assert set(kept[el.CASE_ID]) == {"3"}
    naive_end = pd.Timestamp("2026-01-06").to_pydatetime()
    assert set(filter_by_case_start(LOG, end=naive_end)[el.CASE_ID]) == {"1", "2"}


def test_parse_duration() -> None:
    assert parse_duration("72h").total_seconds() == 72 * 3600
    assert parse_duration("30m").total_seconds() == 1800
    assert parse_duration("5d").days == 5
    assert parse_duration(1.5).total_seconds() == 5400
    with pytest.raises(ValueError):
        parse_duration("soon")


def test_bottlenecks_rank_by_median_wait() -> None:
    r = identify_bottlenecks(LOG, min_cases=1)
    top = r.value["transitions"][0]
    # D -> E waits 4 h (case 1) and 5 h (case 2)
    assert (top["source"], top["target"], top["median_wait_hours"]) == ("D", "E", 4.5)
    assert top["evidence_case_ids"] == ["2", "1"]
    # threshold = 2 x median of all 9 waits (2 h) = 4 h
    assert r.value["threshold_hours"] == 4.0
    assert top["is_bottleneck"]
    flags = {(t["source"], t["target"]): t["is_bottleneck"] for t in r.value["transitions"]}
    assert flags[("B", "C")] is False
    before = {b["activity"]: b["median_wait_hours"] for b in r.value["waiting_before_activity"]}
    assert before["E"] == 4.5 and before["C"] == 1.0


def test_bottleneck_min_cases_and_segments() -> None:
    r = identify_bottlenecks(LOG)  # default min_cases = 3: nothing seen in 3 cases
    assert r.value["transitions"] == []
    seg = identify_bottlenecks(LOG, min_cases=1, case_attributes=ATTRS, segment_by="seg")
    d_e = seg.value["transitions"][0]["segments"]
    assert [(s["segment"], s["median_wait_hours"]) for s in d_e] == [("south", 5.0), ("north", 4.0)]


def test_segment_hotspots() -> None:
    r = identify_bottlenecks(LOG, min_cases=1, case_attributes=ATTRS, min_ratio=1.2)
    spots = {(h["source"], h["target"], h["segment"]): h for h in r.value["segment_hotspots"]}
    south = spots[("D", "E", "south")]
    assert (south["median_wait_hours"], south["others_median_wait_hours"]) == (5.0, 4.0)
    assert south["ratio"] == 1.25
    assert ("D", "E", "north") not in spots
    # numeric attributes are not used as segments
    assert all(h["attribute"] == "seg" for h in r.value["segment_hotspots"])
    strict = identify_bottlenecks(LOG, min_cases=1, case_attributes=ATTRS)
    assert ("D", "E", "south") not in {
        (h["source"], h["target"], h["segment"]) for h in strict.value["segment_hotspots"]
    }
