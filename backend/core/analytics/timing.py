"""Case-level time measures: cycle, processing and waiting time (docs/Glossary.md).

Cycle time      = last end (or start) - first start of the case
Processing time = sum of (end - start) over the case's events   (needs end times)
Waiting time    = sum of (start of next event - end of previous) (start if no end)

Overlapping events give a negative gap; it is counted as 0 wait, so
processing + waiting can exceed the cycle time when work runs in parallel.
"""

from __future__ import annotations

from datetime import datetime

import pandas as pd

from core import event_log as el
from core.process_discovery._common import hours, ordered

CASE_START = "case_start"
CASE_END = "case_end"
CYCLE_HOURS = "cycle_hours"
PROCESSING_HOURS = "processing_hours"
WAITING_HOURS = "waiting_hours"
N_EVENTS = "n_events"
LAST_ACTIVITY = "last_activity"

TIME_ASSUMPTIONS = [
    "cycle time = last event end (start if no end) - first event start",
    "waiting time = start(next event) - end(previous event); negative gaps count as 0",
]


def has_end_times(df: pd.DataFrame) -> bool:
    return bool(df[el.END_TIME].notna().any())


def transitions(df: pd.DataFrame) -> pd.DataFrame:
    """One row per directly-follows pair in ``ordered`` events, with its wait in hours.

    Columns: case_id, source, target, wait_hours, target_start, target_pos.
    """
    nxt = df.groupby(el.CASE_ID, sort=False).shift(-1)
    prev_end = df[el.END_TIME].fillna(df[el.TIMESTAMP])
    out = pd.DataFrame(
        {
            el.CASE_ID: df[el.CASE_ID],
            "source": df[el.ACTIVITY],
            "target": nxt[el.ACTIVITY],
            "wait_hours": hours(nxt[el.TIMESTAMP] - prev_end).clip(lower=0),
            "target_start": nxt[el.TIMESTAMP],
        }
    )
    return out.dropna(subset=["target"])


def case_table(events: pd.DataFrame) -> pd.DataFrame:
    """One row per case: start, end, cycle/processing/waiting hours, event count."""
    df = ordered(events)
    end = df[el.END_TIME].fillna(df[el.TIMESTAMP])
    g = df.assign(_end=end).groupby(el.CASE_ID, sort=False)
    out = pd.DataFrame(
        {
            CASE_START: g[el.TIMESTAMP].min(),
            CASE_END: g["_end"].max(),
            N_EVENTS: g.size(),
            LAST_ACTIVITY: g[el.ACTIVITY].last(),
        }
    )
    out[CASE_END] = out[[CASE_START, CASE_END]].max(axis=1)
    out[CYCLE_HOURS] = hours(out[CASE_END] - out[CASE_START])
    if has_end_times(df):
        dur = hours(df[el.END_TIME] - df[el.TIMESTAMP]).clip(lower=0)
        out[PROCESSING_HOURS] = dur.groupby(df[el.CASE_ID]).sum(min_count=1)
    else:
        out[PROCESSING_HOURS] = float("nan")
    tr = transitions(df)
    out[WAITING_HOURS] = tr.groupby(el.CASE_ID)["wait_hours"].sum().reindex(out.index).fillna(0.0)
    out.index = out.index.astype(str)
    return out


def filter_by_case_start(
    events: pd.DataFrame, start: datetime | None = None, end: datetime | None = None
) -> pd.DataFrame:
    """Keep whole cases whose first event starts in ``[start, end)`` (UTC-aware datetimes)."""
    if start is None and end is None:
        return events

    def utc(value: datetime) -> pd.Timestamp:
        stamp = pd.Timestamp(value)
        return stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")

    ts = pd.to_datetime(events[el.TIMESTAMP], utc=True)
    first = ts.groupby(events[el.CASE_ID]).transform("min")
    keep = pd.Series(True, index=events.index)
    if start is not None:
        keep &= first >= utc(start)
    if end is not None:
        keep &= first < utc(end)
    return events.loc[keep]
