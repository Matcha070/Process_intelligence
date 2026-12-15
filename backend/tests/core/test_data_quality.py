"""Data quality rules DQ-01..08 on a tiny hand-made log."""

from datetime import UTC, datetime

import pandas as pd
import pytest

from core import event_log as el
from core.config.domain_config import FieldMappingConfig
from core.data_quality import prepare_event_log
from core.normalization import ActivityNormalizer, MappingError, apply_field_mapping

MAPPING = FieldMappingConfig(
    case_id="cid", activity="act", timestamp="start", event_end_time="end", resource_id="who"
)
NORMALIZER = ActivityNormalizer({"A": "A", "a_raw": "A", "B": "B", "C": "C"})
NOW = datetime(2026, 12, 1, tzinfo=UTC)


def _raw(rows: list[tuple]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["cid", "act", "start", "end", "who", "segment"])


def _prepare(rows: list[tuple], **kw):
    mapped = apply_field_mapping(_raw(rows), MAPPING, ["segment"])
    return prepare_event_log(
        mapped,
        NORMALIZER,
        source_timezone=kw.pop("tz", "UTC"),
        start_activities=["A"],
        end_activities=["C"],
        now=NOW,
        **kw,
    )


def _issue(summary, code):
    return next((i for i in summary.issues if i.code == code), None)


def test_clean_log_has_no_issues() -> None:
    out = _prepare(
        [
            ("1", "A", "2026-01-01T10:00:00Z", "", "r1", "x"),
            ("1", "B", "2026-01-01T11:00:00Z", "", "r1", "x"),
            ("1", "C", "2026-01-01T12:00:00Z", "", "r1", "x"),
        ]
    )
    s = out.summary
    assert s.issues == []
    assert (s.total_rows, s.imported_rows, s.total_cases, s.complete_cases) == (3, 3, 1, 1)
    assert s.metrics["mapping_coverage"] == 1.0
    assert list(out.events[el.ACTIVITY]) == ["A", "B", "C"]
    assert list(out.events["segment"]) == ["x", "x", "x"]


def test_each_rule_counts_rows() -> None:
    out = _prepare(
        [
            ("1", "A", "2026-01-01T10:00:00Z", "", "r1", "x"),
            ("1", "a_raw", "2026-01-01T10:00:00Z", "", "r1", "x"),  # DQ-04 dup after normalize
            ("1", "C", "2026-01-01T12:00:00Z", "", "r1", "x"),
            ("", "A", "2026-01-01T10:00:00Z", "", "r1", "x"),  # DQ-01
            ("2", "A", "not a date", "", "r1", "x"),  # DQ-02
            ("2", "B", "2026-01-02T10:00:00Z", "2026-01-02T09:00:00Z", "r1", "x"),  # DQ-05
            ("3", "A", "2030-01-01T00:00:00Z", "", "r1", "x"),  # DQ-03 future
            ("3", "Zed", "2030-01-01T01:00:00Z", "", "r1", "x"),  # DQ-06 + DQ-08 (no end)
            ("4", "B", "2026-01-03T00:00:00Z", "", "r2", "x"),  # DQ-07 + DQ-08
        ]
    )
    s = out.summary
    counts = {i.code: i.count for i in s.issues}
    assert counts == {
        "DQ-01": 1,
        "DQ-02": 1,
        "DQ-03": 2,
        "DQ-04": 1,
        "DQ-05": 1,
        "DQ-06": 1,
        "DQ-07": 1,
        "DQ-08": 2,
    }
    assert s.total_rows == 9
    assert s.rejected_rows == 3
    assert s.imported_rows == 5  # 9 - 3 rejected - 1 duplicate
    assert s.total_cases == 3
    assert s.complete_cases == 1
    assert s.unmapped_activities == {"Zed": 1}
    assert "UNMAPPED:Zed" in set(out.events[el.ACTIVITY])
    assert _issue(s, "DQ-02").examples == ["row 5 (case 2)"]
    assert s.metrics["case_completeness"] == pytest.approx(1 / 3, abs=1e-4)


def test_naive_times_use_source_timezone_and_end_up_utc() -> None:
    out = _prepare(
        [("1", "A", "2026-01-01 17:00:00", "2026-01-01 17:30:00", "r", "x")], tz="Asia/Bangkok"
    )
    ts = out.events.loc[0, el.TIMESTAMP]
    assert ts == pd.Timestamp("2026-01-01T10:00:00Z")
    assert str(ts.tz) == "UTC"
    assert out.events.loc[0, el.END_TIME] == pd.Timestamp("2026-01-01T10:30:00Z")


def test_explicit_offset_wins_over_source_timezone() -> None:
    out = _prepare([("1", "A", "2026-01-01T17:00:00+07:00", "", "r", "x")], tz="America/New_York")
    assert out.events.loc[0, el.TIMESTAMP] == pd.Timestamp("2026-01-01T10:00:00Z")


def test_mapping_to_missing_column_raises() -> None:
    bad = FieldMappingConfig(case_id="nope", activity="act", timestamp="start")
    with pytest.raises(MappingError, match="nope"):
        apply_field_mapping(_raw([]), bad)


def test_normalizer_loose_match_and_unmapped() -> None:
    n = ActivityNormalizer({"Picking": "Picking", "pick_done": "Picking"})
    assert n.normalize_one("Pick Done") == "Picking"
    assert n.normalize_one(" PICKING ") == "Picking"
    assert n.normalize_one("Packing") == "UNMAPPED:Packing"


def test_normalizer_rejects_ambiguous_aliases() -> None:
    with pytest.raises(ValueError, match="ambiguous"):
        ActivityNormalizer({"x_y": "A", "X Y": "B"})


def test_every_row_rejected_gives_empty_log_not_error() -> None:
    out = _prepare(
        [
            ("1", "A", "not a date", "", "r1", "x"),
            ("1", "B", "", "", "r1", "x"),
        ]
    )
    s = out.summary
    assert out.events.empty
    assert (s.total_rows, s.imported_rows, s.rejected_rows) == (2, 0, 2)
    assert _issue(s, "DQ-06") is None
