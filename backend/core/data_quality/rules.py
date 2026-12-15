"""Data quality rules DQ-01 to DQ-08 (docs/DataModel.md section 2).

``prepare_event_log`` is a pure function: mapped raw rows in, a clean standard
event log plus a ``DataQualitySummary`` out. It never touches the database.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

import pandas as pd
from pydantic import BaseModel, Field

from core import event_log as el
from core.normalization.activities import UNMAPPED_PREFIX, ActivityNormalizer

Level = Literal["error", "warning", "info"]
MAX_EXAMPLES = 5
EARLIEST_PLAUSIBLE = pd.Timestamp("2000-01-01", tz="UTC")

_DESCRIPTIONS: dict[str, tuple[Level, str]] = {
    "DQ-01": ("error", "required field missing (case_id / activity / timestamp); row skipped"),
    "DQ-02": ("error", "timestamp could not be parsed; row skipped"),
    "DQ-03": ("warning", "timestamp in the future or before 2000; imported and flagged"),
    "DQ-04": ("warning", "duplicate event (case + activity + timestamp + resource); first kept"),
    "DQ-05": ("error", "event end time before start time; row skipped"),
    "DQ-06": ("warning", f"activity not in mapping; imported as '{UNMAPPED_PREFIX}<raw name>'"),
    "DQ-07": ("info", "case has only one event"),
    "DQ-08": ("info", "case lacks a configured start or end activity; treated as incomplete"),
}


class DataQualityIssue(BaseModel):
    code: str
    level: Level
    description: str
    count: int = Field(ge=0)
    examples: list[str] = Field(default_factory=list)


class DataQualitySummary(BaseModel):
    total_rows: int
    imported_rows: int
    rejected_rows: int
    total_cases: int
    complete_cases: int
    source_timezone: str
    issues: list[DataQualityIssue]
    metrics: dict[str, float]
    unmapped_activities: dict[str, int] = Field(default_factory=dict)


@dataclass
class PreparedEventLog:
    events: pd.DataFrame
    summary: DataQualitySummary


def _blank(series: pd.Series) -> pd.Series:
    return series.isna() | series.astype("string").str.strip().eq("")


def _parse_times(series: pd.Series, source_timezone: str) -> pd.Series:
    """Parse each value to UTC. Values with an offset keep it; naive values are read
    in ``source_timezone`` (rule R8). Unparseable values become NaT."""

    def one(value: object) -> pd.Timestamp:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return pd.NaT
        text = str(value).strip()
        if not text:
            return pd.NaT
        try:
            ts = pd.Timestamp(text)
        except (ValueError, TypeError):
            return pd.NaT
        if ts is pd.NaT:
            return pd.NaT
        if ts.tzinfo is None:
            try:
                ts = ts.tz_localize(source_timezone, ambiguous="NaT", nonexistent="NaT")
            except (ValueError, TypeError):
                return pd.NaT
            if ts is pd.NaT:
                return pd.NaT
        return ts.tz_convert("UTC")

    return pd.to_datetime(series.map(one), utc=True)


def _examples(df: pd.DataFrame, mask: pd.Series) -> list[str]:
    rows = df.loc[mask].head(MAX_EXAMPLES)
    return [f"row {r[el.SOURCE_ROW]} (case {r[el.CASE_ID]})" for _, r in rows.iterrows()]


def _rate(part: int, whole: int) -> float:
    return round(part / whole, 4) if whole else 0.0


def prepare_event_log(
    mapped: pd.DataFrame,
    normalizer: ActivityNormalizer,
    *,
    source_timezone: str = "UTC",
    start_activities: list[str] | None = None,
    end_activities: list[str] | None = None,
    now: datetime | None = None,
) -> PreparedEventLog:
    """Validate and clean a mapped event table (output of ``apply_field_mapping``)."""
    now_ts = pd.Timestamp(now or datetime.now(UTC))
    df = mapped.copy()
    total = len(df)
    counts: dict[str, int] = {}
    examples: dict[str, list[str]] = {}

    def record(code: str, mask: pd.Series, frame: pd.DataFrame) -> None:
        counts[code] = int(mask.sum())
        examples[code] = _examples(frame, mask)

    for col in (el.CASE_ID, el.ACTIVITY_RAW, el.RESOURCE, el.SOURCE_RECORD_ID):
        df[col] = df[col].astype("string").str.strip()
        df.loc[df[col].eq(""), col] = pd.NA

    # DQ-01 required fields
    missing = _blank(df[el.CASE_ID]) | _blank(df[el.ACTIVITY_RAW]) | _blank(df[el.TIMESTAMP])
    record("DQ-01", missing, df)
    df = df.loc[~missing].copy()

    # DQ-02 unparseable timestamps (start, or an end time that is present)
    start = _parse_times(df[el.TIMESTAMP], source_timezone)
    end = _parse_times(df[el.END_TIME], source_timezone)
    bad_end = ~_blank(df[el.END_TIME]) & end.isna()
    bad_time = start.isna() | bad_end
    df[el.TIMESTAMP] = start
    df[el.END_TIME] = end
    record("DQ-02", bad_time, df)
    df = df.loc[~bad_time].copy()

    # DQ-05 end before start
    reversed_ = df[el.END_TIME].notna() & (df[el.END_TIME] < df[el.TIMESTAMP])
    record("DQ-05", reversed_, df)
    df = df.loc[~reversed_].copy()

    # DQ-03 implausible times: keep, but flag
    implausible = (df[el.TIMESTAMP] > now_ts) | (df[el.TIMESTAMP] < EARLIEST_PLAUSIBLE)
    record("DQ-03", implausible, df)
    df[el.DQ_FLAGS] = [["DQ-03"] if flag else [] for flag in implausible]

    # DQ-06 activity normalization
    df[el.ACTIVITY] = normalizer.normalize(df[el.ACTIVITY_RAW])
    # astype: when every row was rejected above, the empty column is not str dtype
    unmapped = df[el.ACTIVITY].astype("string").str.startswith(UNMAPPED_PREFIX).fillna(False)
    record("DQ-06", unmapped, df)
    unmapped_names = df.loc[unmapped, el.ACTIVITY_RAW].value_counts().to_dict()

    # DQ-04 duplicates: keep the first occurrence in file order
    key = [el.CASE_ID, el.ACTIVITY, el.TIMESTAMP, el.RESOURCE]
    dup = df.duplicated(subset=key, keep="first")
    record("DQ-04", dup, df)
    df = df.loc[~dup].copy()

    df = df.sort_values([el.CASE_ID, el.TIMESTAMP, el.SOURCE_ROW], kind="stable")
    df = df.reset_index(drop=True)

    # DQ-07 / DQ-08 are case-level and informational
    per_case = df.groupby(el.CASE_ID, sort=False)
    sizes = per_case.size()
    single = sizes[sizes == 1].index
    counts["DQ-07"] = len(single)
    examples["DQ-07"] = [f"case {c}" for c in list(single)[:MAX_EXAMPLES]]

    starts, ends = set(start_activities or []), set(end_activities or [])
    first = per_case[el.ACTIVITY].first()
    last = per_case[el.ACTIVITY].last()
    complete = pd.Series(True, index=first.index)
    if starts:
        complete &= first.isin(starts)
    if ends:
        complete &= last.isin(ends)
    incomplete = complete[~complete].index
    counts["DQ-08"] = len(incomplete) if (starts or ends) else 0
    examples["DQ-08"] = (
        [f"case {c}" for c in list(incomplete)[:MAX_EXAMPLES]] if (starts or ends) else []
    )

    issues = [
        DataQualityIssue(
            code=code,
            level=_DESCRIPTIONS[code][0],
            description=_DESCRIPTIONS[code][1],
            count=counts.get(code, 0),
            examples=examples.get(code, []),
        )
        for code in sorted(_DESCRIPTIONS)
        if counts.get(code, 0) > 0
    ]
    rejected = counts["DQ-01"] + counts["DQ-02"] + counts["DQ-05"]
    n_cases = int(sizes.shape[0])
    n_complete = int(complete.sum()) if n_cases else 0
    summary = DataQualitySummary(
        total_rows=total,
        imported_rows=len(df),
        rejected_rows=rejected,
        total_cases=n_cases,
        complete_cases=n_complete,
        source_timezone=source_timezone,
        issues=issues,
        metrics={
            "missing_field_rate": _rate(counts["DQ-01"], total),
            "invalid_timestamp_rate": _rate(counts["DQ-02"] + counts["DQ-05"], total),
            "duplicate_event_rate": _rate(counts["DQ-04"], total),
            "mapping_coverage": 1.0 - _rate(counts["DQ-06"], total - rejected)
            if total - rejected
            else 0.0,
            "case_completeness": _rate(n_complete, n_cases),
        },
        unmapped_activities={str(k): int(v) for k, v in unmapped_names.items()},
    )
    return PreparedEventLog(events=df, summary=summary)
