"""Phase 6 Definition of Done: the second domain (Banking Loan Approval) runs on
the unchanged core and finds the problems planted in its SIMULATED sample.

Pass criteria come from docs/Evaluation.md section 1 (GT-B1 .. GT-B3). Nothing
here is banking-specific code: the log is read through the domain config only,
the same way as any other domain.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

import pandas as pd
import pytest

from core import event_log as el
from core.analytics import calculate_kpi, identify_bottlenecks
from core.analytics.kpi import case_outcomes
from core.anomaly_detection import detect_anomalies
from core.config import DomainConfig, load_domain_config
from core.conformance import check_conformance
from core.process_discovery import analyze_variants, discover_dfg
from core.root_cause import analyze_candidate_factors
from core.simulation import build_simulation_model, compare_scenarios

REPO = Path(__file__).resolve().parents[3]
CONFIG = REPO / "backend" / "domain_config" / "banking" / "loan_approval.yaml"
CSV = REPO / "datasets" / "banking" / "loan_events.csv"
GT = json.loads((REPO / "datasets" / "banking" / "ground_truth.json").read_text("utf-8"))


@cache
def load_log(csv: Path, config: Path) -> tuple[pd.DataFrame, pd.DataFrame, DomainConfig]:
    """Read any domain's raw CSV into the standard event log, via its config only."""
    cfg = load_domain_config(config)
    raw = pd.read_csv(csv, dtype=str)
    fm = cfg.field_mapping
    aliases = cfg.alias_map()
    events = pd.DataFrame(
        {
            el.CASE_ID: raw[fm.case_id],
            el.ACTIVITY: raw[fm.activity].map(lambda a: aliases.get(a, a)),
            el.TIMESTAMP: pd.to_datetime(raw[fm.timestamp], utc=True, format="ISO8601"),
            el.END_TIME: pd.to_datetime(raw[fm.event_end_time], utc=True, format="ISO8601"),
            el.RESOURCE: raw[fm.resource_id],
            el.SOURCE_ROW: range(1, len(raw) + 1),
        }
    )
    attrs = raw.groupby(fm.case_id)[[a.name for a in cfg.case_attributes]].first()
    for a in cfg.case_attributes:
        if a.type == "number":
            attrs[a.name] = pd.to_numeric(attrs[a.name])
    return events, attrs, cfg


@pytest.fixture(scope="module")
def sample() -> tuple[pd.DataFrame, pd.DataFrame, DomainConfig]:
    return load_log(CSV, CONFIG)


def _kpi(cfg: DomainConfig, kpi_id: str):  # noqa: ANN202
    return next(k for k in cfg.kpis if k.id == kpi_id)


def test_every_raw_step_maps_to_a_declared_activity(sample) -> None:
    events, _, cfg = sample
    declared = {a.name for a in cfg.activities}
    assert set(events[el.ACTIVITY]) <= declared
    assert events[el.CASE_ID].nunique() == GT["n_cases"]
    assert len(events) == GT["n_events"]


def test_all_kpis_compute(sample) -> None:
    events, attrs, cfg = sample
    for kpi in cfg.kpis:
        r = calculate_kpi(events, kpi, case_attributes=attrs)
        assert 0 < r.n_cases <= GT["n_cases"], kpi.id
        assert r.value["value"] is not None, kpi.id
    rej = calculate_kpi(events, _kpi(cfg, "rejection_rate"))
    assert rej.value["value"] == pytest.approx(GT["measured"]["rejection_rate_pct"], abs=0.01)


def test_discovery_and_variants(sample) -> None:
    events, _, cfg = sample
    dfg = discover_dfg(events)
    nodes = {n["activity"] for n in dfg.value["nodes"]}
    assert set(cfg.reference_model.happy_path) <= nodes
    variants = analyze_variants(events)
    top = variants.value["variants"][0]["activities"]
    assert top == cfg.reference_model.happy_path


def test_gt_b1_br07_manual_review(sample) -> None:
    events, attrs, cfg = sample
    r = calculate_kpi(events, _kpi(cfg, "manual_review_time"), case_attributes=attrs,
                      group_by="branch")  # fmt: skip
    segs = {s["segment"]: s["value"] for s in r.value["segments"]}
    measured = GT["measured"]["GT-B1_median_manual_review_hours_by_branch"]
    assert segs == pytest.approx(measured, abs=0.01)
    others = [v for b, v in segs.items() if b != "BR-07"]
    assert segs["BR-07"] > 2 * max(others)
    # Bottleneck report: the wait before Manual Review at BR-07 is a top-3 hotspot.
    b = identify_bottlenecks(events, case_attributes=attrs)
    top3 = [(h["target"], h["attribute"], h["segment"]) for h in b.value["segment_hotspots"][:3]]
    assert ("Manual Review", "branch", "BR-07") in top3


def test_gt_b2_four_eyes_all_found(sample) -> None:
    events, _, cfg = sample
    r = check_conformance(events, cfg.business_rules, rule_ids=["four_eyes"])
    found = set(r.value["rules"][0]["case_ids"])
    assert found == set(GT["problems"]["GT-B2"]["case_ids"])  # recall and precision 100%


def test_other_rules_hold(sample) -> None:
    events, _, cfg = sample
    r = check_conformance(events, cfg.business_rules,
                          rule_ids=["assess_before_decide", "sign_before_disburse"])  # fmt: skip
    assert all(rule["violations"] == 0 for rule in r.value["rules"])


def test_gt_b3_online_document_rework(sample) -> None:
    events, attrs, cfg = sample
    r = calculate_kpi(events, _kpi(cfg, "rework_rate"), case_attributes=attrs, group_by="channel")
    segs = {s["segment"]: s["value"] for s in r.value["segments"]}
    assert r.value["segments"][0]["segment"] == "online"
    assert segs == pytest.approx(GT["measured"]["GT-B3_doc_rework_rate_pct_by_channel"], abs=0.01)
    assert segs["online"] > 3 * max(segs["branch"], segs["agent"])


def test_root_cause_points_at_channel_for_rework(sample) -> None:
    events, attrs, cfg = sample
    outcomes = case_outcomes(events, _kpi(cfg, "rework_rate"))
    r = analyze_candidate_factors(outcomes.flag, attrs)
    assert r.value["factors"][0]["attribute"] == "channel"


def test_anomaly_detection_runs(sample) -> None:
    events, _, _ = sample
    r = detect_anomalies(events)
    assert r.n_cases == GT["n_cases"]


def test_simulation_baseline_with_branch_pools(sample) -> None:
    events, attrs, cfg = sample
    parts = {p.activity: p.partition_by for p in cfg.simulation.resource_pools}
    model = build_simulation_model(events, attrs, parts)
    r = compare_scenarios(model, [], kpis=cfg.kpis, replications=10)
    v = r.value["baseline_validation"]
    assert v["within_tolerance"] and v["error_pct"] <= 10
