from __future__ import annotations

from datetime import datetime

import pandas as pd

from core import event_log as el

REQUIRED = (el.CASE_ID, el.ACTIVITY, el.TIMESTAMP)


def check_columns(events: pd.DataFrame) -> None:
    missing = [c for c in REQUIRED if c not in events.columns]
    if missing:
        raise ValueError(f"event log is missing columns: {missing}")


def ordered(events: pd.DataFrame) -> pd.DataFrame:
    """Events sorted by case then time; ``event_end_time`` added if absent."""
    check_columns(events)
    df = events.copy()
    if el.END_TIME not in df.columns:
        df[el.END_TIME] = pd.NaT
    df[el.TIMESTAMP] = pd.to_datetime(df[el.TIMESTAMP], utc=True)
    df[el.END_TIME] = pd.to_datetime(df[el.END_TIME], utc=True)
    sort_cols = [el.CASE_ID, el.TIMESTAMP]
    if el.SOURCE_ROW in df.columns:
        sort_cols.append(el.SOURCE_ROW)
    return df.sort_values(sort_cols, kind="stable").reset_index(drop=True)


def period(df: pd.DataFrame) -> tuple[datetime, datetime] | None:
    if df.empty:
        return None
    last = df[el.END_TIME].fillna(df[el.TIMESTAMP]).max()
    return (
        df[el.TIMESTAMP].min().to_pydatetime(),
        max(last, df[el.TIMESTAMP].max()).to_pydatetime(),
    )


def hours(td: pd.Series) -> pd.Series:
    return td.dt.total_seconds() / 3600.0


def r3(x: float) -> float | None:
    return None if pd.isna(x) else round(float(x), 3)
