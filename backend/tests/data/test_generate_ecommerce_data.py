"""Tests for scripts/generate_ecommerce_data.py (synthetic data with ground truth)."""

from __future__ import annotations

import csv
import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts" / "generate_ecommerce_data.py"
CONFIG = (
    REPO_ROOT / "backend" / "domain_config" / "ecommerce" / "order_to_delivery.yaml"
)

spec = importlib.util.spec_from_file_location("generate_ecommerce_data", SCRIPT)
gen = importlib.util.module_from_spec(spec)
assert spec.loader is not None
sys.modules[spec.name] = gen  # dataclasses need the module registered
spec.loader.exec_module(gen)


@pytest.fixture(scope="module")
def out_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    d = tmp_path_factory.mktemp("ecommerce")
    assert gen.main(["--cases", "200", "--seed", "42", "--out", str(d)]) == 0
    return d


@pytest.fixture(scope="module")
def truth(out_dir: Path) -> dict:
    return json.loads((out_dir / gen.GT_NAME).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def rows(out_dir: Path) -> list[dict[str, str]]:
    with (out_dir / gen.CSV_NAME).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _traces(rows: list[dict[str, str]]) -> dict[str, list[str]]:
    aliases = gen.load_aliases(CONFIG)
    to_name = {al: name for name, als in aliases.items() for al in als} | {
        n: n for n in aliases
    }
    traces: dict[str, list[str]] = {}
    for r in sorted(
        rows, key=lambda r: (r["order_id"], r["event_start"], r["source_event_id"])
    ):
        traces.setdefault(r["order_id"], []).append(to_name[r["event_name"]])
    return traces


def test_csv_validates_against_event_schema(out_dir: Path) -> None:
    report = gen.validate_csv(out_dir / gen.CSV_NAME, CONFIG)
    assert report["rows"] > 200 * 5
    assert report["errors"] == 0


def test_deterministic_for_same_seed(out_dir: Path, tmp_path: Path) -> None:
    gen.main(["--cases", "200", "--seed", "42", "--out", str(tmp_path)])
    assert (tmp_path / gen.CSV_NAME).read_bytes() == (
        out_dir / gen.CSV_NAME
    ).read_bytes()


def test_every_case_starts_and_ends_per_config(rows: list[dict[str, str]]) -> None:
    traces = _traces(rows)
    assert len(traces) == 200
    for trace in traces.values():
        assert trace[0] == "Order Placed"
        assert trace[-1] in {"Delivered", "Cancelled", "Returned"}


def test_gt_e1_wh_b_packing_wait_about_3x(truth: dict) -> None:
    w = truth["measured"]["GT-E1_median_packing_wait_min_by_warehouse"]
    assert w["WH-B"] >= 2.5 * max(w["WH-A"], w["WH-C"])


def test_gt_e2_carrier_c_fails_more(truth: dict) -> None:
    f = truth["measured"]["GT-E2_failed_delivery_pct_by_carrier"]
    assert f["CARRIER-C"] >= 10
    assert f["CARRIER-A"] <= 6 and f["CARRIER-B"] <= 6


def test_gt_e3_cases_ship_before_payment_and_only_those(
    rows: list[dict[str, str]], truth: dict
) -> None:
    violating = set()
    for case_id, trace in _traces(rows).items():
        if "Handed to Carrier" in trace:
            pay = (
                trace.index("Payment Confirmed")
                if "Payment Confirmed" in trace
                else len(trace)
            )
            if trace.index("Handed to Carrier") < pay:
                violating.add(case_id)
    assert violating == set(truth["problems"]["GT-E3"]["case_ids"])
    assert len(violating) == 2  # ~1% of 200


def test_gt_e4_injected_cases_exceed_5x_median(truth: dict) -> None:
    injected = set(truth["problems"]["GT-E4"]["case_ids"])
    assert len(injected) == 4  # ~2% of 200
    assert injected <= set(truth["measured"]["GT-E4_cases_over_5x_median"])


def test_gt_e5_fragile_repicks_more(truth: dict) -> None:
    r = truth["measured"]["GT-E5_repick_pct"]
    assert r["fragile"] >= 4 * r["other"]


def test_gt_e6_promo_week_volume_and_waits(truth: dict) -> None:
    m = truth["measured"]
    assert (
        m["GT-E6_orders_per_day"]["promo_week"]
        >= 2.5 * m["GT-E6_orders_per_day"]["other_days"]
    )
    w = m["GT-E6_median_packing_wait_min"]
    assert w["promo_week"] > 1.5 * w["other_days"]


def test_some_events_use_raw_aliases(rows: list[dict[str, str]]) -> None:
    canonical = set(gen.load_aliases(CONFIG))
    raw = [r for r in rows if r["event_name"] not in canonical]
    assert 0 < len(raw) < 0.15 * len(rows)


def test_timestamps_are_local_with_offset(rows: list[dict[str, str]]) -> None:
    assert all(r["event_start"].endswith("+07:00") for r in rows)
