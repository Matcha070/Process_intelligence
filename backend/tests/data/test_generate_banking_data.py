"""Tests for scripts/generate_banking_data.py (SIMULATED loan data with ground truth)."""

from __future__ import annotations

import csv
import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / "scripts" / "generate_banking_data.py"
COMMITTED = REPO_ROOT / "datasets" / "banking"

spec = importlib.util.spec_from_file_location("generate_banking_data", SCRIPT)
gen = importlib.util.module_from_spec(spec)
assert spec.loader is not None
sys.modules[spec.name] = gen  # dataclasses need the module registered
spec.loader.exec_module(gen)


@pytest.fixture(scope="module")
def out_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    d = tmp_path_factory.mktemp("banking")
    assert gen.main(["--cases", "200", "--seed", "42", "--out", str(d)]) == 0
    return d


def test_committed_sample_is_reproducible(out_dir: Path) -> None:
    for name in (gen.CSV_NAME, gen.GT_NAME):
        assert (out_dir / name).read_bytes() == (COMMITTED / name).read_bytes(), name


def test_columns_and_timezone(out_dir: Path) -> None:
    with (out_dir / gen.CSV_NAME).open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0]) == gen.CSV_COLUMNS
    assert all(r["started_at"].endswith("+07:00") for r in rows)
    assert all(r["started_at"] <= r["finished_at"] for r in rows)
    assert len({r["source_event_id"] for r in rows}) == len(rows)


def test_ground_truth_shape(out_dir: Path) -> None:
    gt = json.loads((out_dir / gen.GT_NAME).read_text(encoding="utf-8"))
    assert gt["n_cases"] == 200
    assert len(gt["problems"]["GT-B2"]["case_ids"]) == 1  # 0.5% of 200, at least one
    rework = gt["measured"]["GT-B3_doc_rework_rate_pct_by_channel"]
    assert rework["online"] > 3 * max(rework["branch"], rework["agent"])
    review = gt["measured"]["GT-B1_median_manual_review_hours_by_branch"]
    assert max(review, key=review.get) == "BR-07"


def test_small_and_other_seed_runs(tmp_path: Path) -> None:
    assert gen.main(["--cases", "5", "--seed", "1", "--out", str(tmp_path)]) == 0
    gt = json.loads((tmp_path / gen.GT_NAME).read_text(encoding="utf-8"))
    assert gt["n_cases"] == 5 and len(gt["problems"]["GT-B2"]["case_ids"]) == 1
