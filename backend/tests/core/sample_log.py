"""Load the SIMULATED e-commerce sample as a standard event log (no database)."""

from __future__ import annotations

from functools import cache
from pathlib import Path

import pandas as pd

from core import event_log as el
from core.config import DomainConfig, load_domain_config

REPO = Path(__file__).resolve().parents[3]
CSV = REPO / "datasets" / "ecommerce" / "orders_events.csv"
CONFIG = REPO / "backend" / "domain_config" / "ecommerce" / "order_to_delivery.yaml"
GROUND_TRUTH = REPO / "datasets" / "ecommerce" / "ground_truth.json"


@cache
def load_sample() -> tuple[pd.DataFrame, pd.DataFrame, DomainConfig]:
    cfg = load_domain_config(CONFIG)
    raw = pd.read_csv(CSV, dtype=str)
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
    names = [a.name for a in cfg.case_attributes]
    attrs = raw.groupby(fm.case_id)[names].first()
    attrs["order_value"] = pd.to_numeric(attrs["order_value"])
    return events, attrs, cfg
