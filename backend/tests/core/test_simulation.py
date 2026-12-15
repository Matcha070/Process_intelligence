"""What-if simulation (Phase 5) on logs small enough to check by hand.

Log (times in hours after 2026-01-05 00:00 UTC):
  c1 (site=x): A 0.0-0.0 by SYS, B 0.0-1.0 by R1
  c2 (site=y): A 0.5-0.5 by SYS, B 2.0-3.0 by R1
A has no service time, so it has no resource pool; B has one pool with
capacity 1 (one resource, R1). Wait before c2's B = 2.0 - 0.5 = 1.5 h.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from pydantic import TypeAdapter, ValidationError

from core import event_log as el
from core.analytics.kpi import kpi_values_by_case_group
from core.config import DomainConfig
from core.config.analytics_config import KpiDefinition
from core.simulation import (
    Scenario,
    build_simulation_model,
    compare_scenarios,
    compile_scenario,
    sensitivity_analysis,
)
from core.simulation.engine import simulate_replication
from tests.core.sample_log import load_sample

T0 = pd.Timestamp("2026-01-05T00:00:00Z")


def _h(x: float) -> pd.Timestamp:
    return T0 + pd.Timedelta(hours=x)


LOG = pd.DataFrame(
    [
        ("c1", "A", _h(0), _h(0), "SYS"),
        ("c1", "B", _h(0), _h(1), "R1"),
        ("c2", "A", _h(0.5), _h(0.5), "SYS"),
        ("c2", "B", _h(2), _h(3), "R1"),
    ],
    columns=[el.CASE_ID, el.ACTIVITY, el.TIMESTAMP, el.END_TIME, el.RESOURCE],
)
ATTRS = pd.DataFrame({"site": ["x", "y"]}, index=["c1", "c2"])


def _model(partition: dict | None = None):
    return build_simulation_model(LOG, ATTRS, partition)


def _sc(*changes: dict) -> Scenario:
    return Scenario(name="s", changes=list(changes))


def test_build_model_by_hand() -> None:
    m = _model()
    assert m.pool_capacity == {("B", "*"): 1}
    assert list(m.arrival_offsets_hours) == [0.0, 0.5]
    c2 = next(t for t in m.templates if t.case_id == "c2")
    assert [(s.activity, s.delay_hours, s.service_hours) for s in c2.steps] == [
        ("A", 0.0, 0.0),
        ("B", 1.5, 1.0),
    ]
    assert c2.attributes == {"site": "y"}
    assert m.actual_cycle_hours.to_dict() == {"c1": 1.0, "c2": 2.5}


def test_partitioned_pools() -> None:
    m = _model({"B": "site"})
    assert m.pool_capacity == {("B", "x"): 1, ("B", "y"): 1}


def test_replay_reproduces_the_log() -> None:
    m = _model()
    out = simulate_replication(
        compile_scenario(m, _sc()), m.arrival_offsets_hours, np.array([0, 1])
    )
    assert list(out.cycle_hours) == [1.0, 2.5]
    assert out.queue_hours.sum() == 0.0
    assert out.pool_busy_hours[("B", "*")] == 2.0


def test_queue_and_extra_capacity() -> None:
    """Both arrivals use c1's template: the second waits 0.5 h for R1."""
    m = _model()
    idx = np.array([0, 0])
    out = simulate_replication(compile_scenario(m, _sc()), m.arrival_offsets_hours, idx)
    assert list(out.cycle_hours) == [1.0, 1.5]
    assert list(out.queue_hours) == [0.0, 0.5]
    more = compile_scenario(m, _sc({"type": "capacity", "activity": "B", "capacity_delta": 1}))
    assert more.capacity == {("B", "*"): 2}
    out2 = simulate_replication(more, m.arrival_offsets_hours, idx)
    assert list(out2.cycle_hours) == [1.0, 1.0]


def test_factors_and_segments() -> None:
    m = _model()
    c = compile_scenario(
        m,
        _sc(
            {"type": "waiting_time", "activity": "B", "segment": {"site": "y"}, "factor": 0.5},
            {"type": "service_time", "factor": 2},
            {"type": "arrival_rate", "factor": 2},
        ),
    )
    assert c.steps[1][1][:2] == (0.75, 2.0)  # c2: wait halved, service doubled
    assert c.steps[0][1][:2] == (0.0, 2.0)  # c1 is not in the segment
    out = simulate_replication(c, m.arrival_offsets_hours, np.array([0, 1]))
    # c1: B 0-2. c2 arrives 0.25, ready 1.0, waits for R1 until 2, B 2-4
    assert list(out.start) == [0.0, 0.25]
    assert list(out.end) == [2.0, 4.0]


@pytest.mark.parametrize(
    "change, message",
    [
        ({"type": "capacity", "activity": "Z", "capacity_delta": 1}, "unknown activity"),
        ({"type": "capacity", "activity": "A", "capacity_delta": 1}, "has no resource pool"),
        ({"type": "capacity", "activity": "B", "capacity_delta": -1}, "below 1"),
        (
            {"type": "capacity", "activity": "B", "capacity_delta": 1, "segment": {"site": "x"}},
            "is set per",
        ),
        ({"type": "waiting_time", "factor": 0.5, "segment": {"site": "z"}}, "no case has"),
        ({"type": "waiting_time", "factor": 0.5, "segment": {"nope": "z"}}, "unknown case"),
    ],
)
def test_invalid_scenarios(change: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        compile_scenario(_model(), _sc(change))


@pytest.mark.parametrize(
    "change",
    [
        {"type": "capacity", "activity": "B"},
        {"type": "service_time"},
        {"type": "arrival_rate", "factor": 2, "activity": "B"},
        {"type": "service_time", "factor": 2, "capacity_delta": 1},
        {"type": "service_time", "factor": 2, "organization_id": "x"},
    ],
)
def test_change_schema(change: dict) -> None:
    with pytest.raises(ValidationError):
        _sc(change)


def test_compare_scenarios_small() -> None:
    m = _model()
    r = compare_scenarios(
        m, [_sc({"type": "capacity", "activity": "B", "capacity_delta": 1})], replications=10
    )
    base, alt = r.value["scenarios"]
    assert base["name"] == "baseline" and r.value["is_estimate"] is True
    assert any("ESTIMATES" in a for a in r.assumptions)  # rule R6
    assert alt["vs_baseline"]["mean_cycle_hours"]["diff"] <= 0
    assert alt["resource_pools"][0]["capacity"] == 2
    assert any("only 2 cases" in w for w in r.warnings)


def test_kpi_values_by_case_group() -> None:
    kpi = TypeAdapter(KpiDefinition).validate_python(
        {"id": "ab", "name": "AB", "type": "duration_between", "from": "A", "to": "B",
         "aggregate": "mean", "unit": "hours"}
    )  # fmt: skip
    values = kpi_values_by_case_group(LOG, kpi, pd.Series({"c1": "g1", "c2": "g2"}))
    assert values == {"g1": 1.0, "g2": 2.5}


def test_config_simulation_section() -> None:
    base = {
        "domain": "d",
        "process": {"name": "p"},
        "field_mapping": {"case_id": "c", "activity": "a", "timestamp": "t"},
        "activities": [{"name": "A"}],
        "case_attributes": [{"name": "site"}],
    }
    ok = DomainConfig.model_validate(
        {**base, "simulation": {"resource_pools": [{"activity": "A", "partition_by": "site"}]}}
    )
    assert ok.simulation.replications == 30
    with pytest.raises(ValidationError, match="unknown activity"):
        DomainConfig.model_validate({**base, "simulation": {"resource_pools": [{"activity": "Z"}]}})
    with pytest.raises(ValidationError, match="not a case attribute"):
        DomainConfig.model_validate(
            {**base, "simulation": {"resource_pools": [{"activity": "A", "partition_by": "x"}]}}
        )


# --- the SIMULATED e-commerce sample (Definition of Done) --------------------


@pytest.fixture(scope="module")
def sample():
    events, attrs, cfg = load_sample()
    parts = {p.activity: p.partition_by for p in cfg.simulation.resource_pools}
    return build_simulation_model(events, attrs, parts), cfg


def test_baseline_matches_data_within_tolerance(sample) -> None:
    """Plan.md Phase 5 DoD / Evaluation.md: median cycle time within 10%, 30 replications."""
    model, cfg = sample
    r = compare_scenarios(model, [], kpis=cfg.kpis)
    v = r.value["baseline_validation"]
    assert r.value["replications"] >= 30
    assert v["within_tolerance"] and v["error_pct"] <= 10
    m = r.value["scenarios"][0]["metrics"]["median_cycle_hours"]
    assert m["ci95_low"] <= m["mean"] <= m["ci95_high"]


def test_sample_scenarios(sample) -> None:
    model, cfg = sample
    seg = {"warehouse_id": "WH-B"}
    r = compare_scenarios(
        model,
        [
            Scenario(
                name="packers +2",
                changes=[
                    {"type": "capacity", "activity": "Packing", "segment": seg, "capacity_delta": 2}
                ],
            ),  # fmt: skip
            Scenario(
                name="WH-B wait like WH-A",
                changes=[
                    {"type": "waiting_time", "activity": "Packing", "segment": seg, "factor": 0.33}
                ],
            ),  # fmt: skip
        ],
        kpis=cfg.kpis,
    )
    _, more, faster = r.value["scenarios"]
    pools = {(p["activity"], p["partition"]): p["capacity"] for p in more["resource_pools"]}
    assert pools[("Packing", "WH-B")] == 6 and pools[("Packing", "WH-A")] == 4
    # the sample's waits are not resource queues: more packers change nothing
    assert not more["vs_baseline"]["median_cycle_hours"]["significant"]
    assert any("idle most of the time" in w for w in r.warnings)
    wait = faster["vs_baseline"]["kpi:packing_wait"]
    assert wait["significant"] and wait["diff"] < 0
    assert r.evidence_case_ids


def test_sensitivity(sample) -> None:
    model, _ = sample
    r = sensitivity_analysis(model, replications=10)
    rows = r.value["parameters"]
    swings = [p["swing"] for p in rows]
    assert swings == sorted(swings, reverse=True)
    assert {"arrival rate"} <= {p["parameter"] for p in rows}
    assert r.value["delta_pct"] == 20


def test_core_simulation_has_no_domain_names() -> None:
    """Rule R1."""
    root = Path(__file__).resolve().parents[2] / "core" / "simulation"
    out = subprocess.run(
        ["grep", "-rniE", "ecommerce|banking|packing|warehouse|WH-", str(root)],
        capture_output=True,
        text=True,
    )
    assert out.stdout == ""
