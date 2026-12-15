"""Phase 3 Definition of Done: find the problems planted in the SIMULATED sample.

Pass criteria come from docs/Evaluation.md section 1 (GT-E1 .. GT-E6).
"""

import json

import pytest

from core.analytics import calculate_kpi, identify_bottlenecks
from core.anomaly_detection import detect_anomalies
from core.conformance import check_conformance
from tests.core.sample_log import GROUND_TRUTH, load_sample

GT = json.loads(GROUND_TRUTH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def sample():
    return load_sample()


def _kpi(cfg, kpi_id):
    return next(k for k in cfg.kpis if k.id == kpi_id)


def test_gt_e1_wh_b_waits_before_packing(sample) -> None:
    events, attrs, cfg = sample
    by_wh = calculate_kpi(events, _kpi(cfg, "packing_wait"), case_attributes=attrs,
                          group_by="warehouse_id")  # fmt: skip
    segs = {s["segment"]: s["value"] for s in by_wh.value["segments"]}
    measured = GT["measured"]["GT-E1_median_packing_wait_min_by_warehouse"]
    assert segs == pytest.approx(measured, abs=0.1)
    # Bottleneck report: WH-B before Packing is among the top 3 segment hotspots.
    b = identify_bottlenecks(events, case_attributes=attrs)
    top3 = [(h["target"], h["attribute"], h["segment"]) for h in b.value["segment_hotspots"][:3]]
    assert ("Packing", "warehouse_id", "WH-B") in top3


def test_gt_e2_carrier_c_failed_deliveries(sample) -> None:
    events, attrs, cfg = sample
    r = calculate_kpi(events, _kpi(cfg, "failed_delivery_rate"), case_attributes=attrs,
                      group_by="shipping_provider")  # fmt: skip
    segs = {s["segment"]: s["value"] for s in r.value["segments"]}
    assert r.value["segments"][0]["segment"] == "CARRIER-C"
    assert segs["CARRIER-C"] > 3 * max(segs["CARRIER-A"], segs["CARRIER-B"])


def test_gt_e3_pay_before_ship_all_found(sample) -> None:
    events, _, cfg = sample
    r = check_conformance(events, cfg.business_rules, rule_ids=["pay_before_ship"])
    found = set(r.value["rules"][0]["case_ids"])
    assert set(GT["problems"]["GT-E3"]["case_ids"]) <= found  # recall 100%


def test_gt_e4_long_cycle_times(sample) -> None:
    events, _, _ = sample
    r = detect_anomalies(events, methods=["cycle_time_iqr"])
    flagged = set(r.value["affected_case_ids"])
    planted = set(GT["problems"]["GT-E4"]["case_ids"])
    over_5x = set(GT["measured"]["GT-E4_cases_over_5x_median"])
    assert len(flagged & planted) / len(planted) >= 0.9
    assert len(flagged & over_5x) / len(over_5x) >= 0.9


def test_gt_e5_fragile_repicking(sample) -> None:
    events, attrs, _ = sample
    from core.config.analytics_config import ReworkRateKpi

    k = ReworkRateKpi(id="repick", name="Re-pick", type="rework_rate", activities=["Picking"])
    r = calculate_kpi(events, k, case_attributes=attrs, group_by="product_category")
    assert r.value["segments"][0]["segment"] == "fragile"


def test_gt_e6_promo_week_visible_in_trend(sample) -> None:
    events, _, cfg = sample
    r = calculate_kpi(events, _kpi(cfg, "packing_wait"), trend="week",
                      timezone=cfg.process.source_timezone)  # fmt: skip
    trend = {t["period_start"]: t for t in r.value["trend"]}
    promo = trend[GT["problems"]["GT-E6"]["parameter"]["promo_week_local"][0]]
    others = [t for p, t in trend.items() if t is not promo and t["n_cases"] >= 10]
    assert promo["value"] == max(t["value"] for t in trend.values() if t["n_cases"] >= 10)
    volumes = sorted(t["n_cases"] for t in others)
    assert promo["n_cases"] > 2 * volumes[len(volumes) // 2]  # > 2x a typical week
