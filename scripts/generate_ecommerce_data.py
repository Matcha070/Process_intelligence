"""Generate a synthetic E-commerce Order-to-Delivery event log with known problems.

All data produced here is SIMULATED (CLAUDE.md rule R7). No real people or orders.

The log embeds the ground-truth problems from docs/Evaluation.md so that later
modules (bottleneck, conformance, anomaly, root cause) can be tested against a
known answer:

    GT-E1  WH-B waits ~3x longer before Packing than the other warehouses
    GT-E2  CARRIER-C has ~15% Delivery Attempt Failed (others ~3%)
    GT-E3  ~1% of cases are Handed to Carrier before Payment Confirmed
    GT-E4  ~2% of cases have a cycle time > 5x the median
    GT-E5  Re-picking happens far more often for product_category=fragile
    GT-E6  The 11.11 promotion week has ~3x the order volume and longer waits

Outputs (in --out, default datasets/ecommerce/):
    orders_events.csv   raw source-format event log (columns per the domain
                        config field_mapping; local Asia/Bangkok timestamps)
    ground_truth.json   which cases carry which injected problem, plus the
                        measured statistics of this particular run

Usage:
    python scripts/generate_ecommerce_data.py --cases 200
    python scripts/generate_ecommerce_data.py --cases 5000 --seed 7 --validate
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = (
    REPO_ROOT / "backend" / "domain_config" / "ecommerce" / "order_to_delivery.yaml"
)
DEFAULT_OUT = REPO_ROOT / "datasets" / "ecommerce"
CSV_NAME = "orders_events.csv"
GT_NAME = "ground_truth.json"

TZ = ZoneInfo("Asia/Bangkok")

# --- simulation parameters (the ground truth lives here) -------------------

PERIOD_START = date(2026, 10, 1)
PERIOD_END = date(2026, 12, 1)  # exclusive; keeps every event before mid-Dec 2026
PROMO_START = date(2026, 11, 9)  # 11.11 week (Mon-Sun)
PROMO_END = date(2026, 11, 16)  # exclusive
PROMO_VOLUME_FACTOR = 3.0  # GT-E6: arrivals per day during promo week
PROMO_WAIT_FACTOR = 2.5  # GT-E6: warehouse/handover waits during promo week

WAREHOUSES = {"WH-A": 0.40, "WH-B": 0.30, "WH-C": 0.30}
PACKING_WAIT_MEDIAN_MIN = {"WH-A": 60.0, "WH-B": 180.0, "WH-C": 60.0}  # GT-E1

CARRIERS = {"CARRIER-A": 0.40, "CARRIER-B": 0.35, "CARRIER-C": 0.25}
FAILED_ATTEMPT_PROB = {"CARRIER-A": 0.03, "CARRIER-B": 0.03, "CARRIER-C": 0.15}  # GT-E2
MAX_ATTEMPTS = 3  # business rule max_attempts

CATEGORIES = {
    "electronics": 0.25,
    "fashion": 0.25,
    "home": 0.20,
    "beauty": 0.15,
    "fragile": 0.15,
}
REPICK_PROB = {"fragile": 0.35}  # GT-E5
REPICK_PROB_DEFAULT = 0.04

PAY_BEFORE_SHIP_VIOLATION_RATE = 0.01  # GT-E3
LONG_CYCLE_RATE = 0.02  # GT-E4
LONG_CYCLE_MULTIPLIER = (6.0, 9.0)  # injected cases end up at 6-9x the median

PAYMENT_FAIL_PROB = 0.03
PAYMENT_RETRY_PROB = 0.6
STOCKOUT_PROB = 0.04
BACKORDER_PROB = 0.7
EARLY_CANCEL_PROB = 0.015
RETURN_PROB = 0.03

SEGMENTS = {"new": 0.30, "regular": 0.55, "vip": 0.15}
PAYMENT_METHODS = {"credit_card": 0.45, "e_wallet": 0.35, "bank_transfer": 0.20}
CHANNELS = {"web": 0.35, "mobile_app": 0.45, "marketplace": 0.20}
PRIORITIES = {"standard": 0.85, "express": 0.15}

CASE_ATTRIBUTES = [
    "order_value",
    "customer_segment",
    "payment_method",
    "shipping_provider",
    "warehouse_id",
    "product_category",
    "sales_channel",
    "priority",
]
CSV_COLUMNS = [
    "source_event_id",
    "order_id",
    "event_name",
    "event_start",
    "event_end",
    "handled_by",
]
CSV_COLUMNS += CASE_ATTRIBUTES


# --- generation -------------------------------------------------------------


@dataclass
class RawEvent:
    activity: str
    start: datetime
    end: datetime
    resource: str


@dataclass
class Case:
    case_id: str
    placed_at: datetime
    attrs: dict[str, Any]
    events: list[RawEvent] = field(default_factory=list)
    injected: list[str] = field(default_factory=list)


def _pick(rng: random.Random, weights: dict[str, float]) -> str:
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def _lognormal_minutes(rng: random.Random, median: float, sigma: float = 0.5) -> float:
    """Positive, right-skewed duration with the given median (minutes)."""
    import math

    return rng.lognormvariate(math.log(median), sigma)


def _is_promo(d: date) -> bool:
    return PROMO_START <= d < PROMO_END


def _arrival_times(rng: random.Random, n: int) -> list[datetime]:
    days = [
        PERIOD_START + timedelta(days=i)
        for i in range((PERIOD_END - PERIOD_START).days)
    ]
    weights = [PROMO_VOLUME_FACTOR if _is_promo(d) else 1.0 for d in days]
    # orders mostly between 08:00 and 23:00 local time, peak in the evening
    hours = list(range(24))
    hour_w = [0.2] * 8 + [
        1,
        1,
        1.2,
        1.2,
        1.5,
        1.2,
        1,
        1,
        1,
        1.2,
        1.5,
        2,
        2.5,
        2.5,
        2,
        1,
    ]
    out = []
    for _ in range(n):
        d = rng.choices(days, weights=weights)[0]
        h = rng.choices(hours, weights=hour_w)[0]
        out.append(
            datetime(
                d.year,
                d.month,
                d.day,
                h,
                rng.randrange(60),
                rng.randrange(60),
                tzinfo=TZ,
            )
        )
    return sorted(out)


def _case_attrs(rng: random.Random) -> dict[str, Any]:
    return {
        "order_value": round(rng.lognormvariate(6.7, 0.7), 2),  # THB, median ~810
        "customer_segment": _pick(rng, SEGMENTS),
        "payment_method": _pick(rng, PAYMENT_METHODS),
        "shipping_provider": _pick(rng, CARRIERS),
        "warehouse_id": _pick(rng, WAREHOUSES),
        "product_category": _pick(rng, CATEGORIES),
        "sales_channel": _pick(rng, CHANNELS),
        "priority": _pick(rng, PRIORITIES),
    }


class _Timeline:
    """Appends events one after another; `t` is the end of the last event."""

    def __init__(self, case: Case) -> None:
        self.case = case
        self.t = case.placed_at

    def add(
        self, activity: str, wait_min: float, dur_min: float, resource: str
    ) -> None:
        start = self.t + timedelta(minutes=wait_min)
        end = start + timedelta(minutes=dur_min)
        self.case.events.append(RawEvent(activity, start, end, resource))
        self.t = end


def _simulate_case(
    rng: random.Random,
    case_id: str,
    placed_at: datetime,
    attrs: dict[str, Any],
    *,
    first_attempt_fails: bool = False,
    repick: bool = False,
    violate_payment_order: bool = False,
    extra_delay_min: float = 0.0,
) -> Case:
    case = Case(case_id, placed_at, attrs)
    wh, carrier = attrs["warehouse_id"], attrs["shipping_provider"]
    promo = PROMO_WAIT_FACTOR if _is_promo(placed_at.date()) else 1.0
    express = 0.6 if attrs["priority"] == "express" else 1.0
    forced_happy = violate_payment_order or extra_delay_min > 0
    tl = _Timeline(case)

    # anomaly delay (GT-E4) is injected before one randomly chosen step
    delay_step = rng.choice(
        ["Picking", "Packing", "Handed to Carrier", "Out for Delivery"]
    )

    def delay(step: str) -> float:
        return extra_delay_min if extra_delay_min and step == delay_step else 0.0

    tl.add("Order Placed", 0, 0, "SYS-SHOP")

    # payment
    if not violate_payment_order:
        if not forced_happy and rng.random() < PAYMENT_FAIL_PROB:
            tl.add("Payment Failed", rng.uniform(1, 5), 0, "PAYMENT-SERVICE")
            if rng.random() < PAYMENT_RETRY_PROB:
                tl.add(
                    "Payment Confirmed",
                    rng.uniform(10, 120),
                    rng.uniform(0, 2),
                    "PAYMENT-SERVICE",
                )
            else:
                tl.add("Cancelled", rng.uniform(30, 240), 0, "CUSTOMER-SERVICE")
                return case
        else:
            tl.add(
                "Payment Confirmed",
                rng.uniform(1, 15),
                rng.uniform(0, 2),
                "PAYMENT-SERVICE",
            )

    # inventory
    if not forced_happy and rng.random() < STOCKOUT_PROB:
        tl.add("Inventory Unavailable", rng.uniform(1, 10), 0, "WMS")
        if rng.random() < BACKORDER_PROB:
            tl.add("Backorder", rng.uniform(5, 30), 0, "WMS")
            tl.add("Inventory Allocated", rng.uniform(24 * 60, 4 * 24 * 60), 0, "WMS")
        else:
            tl.add("Cancelled", rng.uniform(30, 240), 0, "CUSTOMER-SERVICE")
            return case
    else:
        tl.add("Inventory Allocated", rng.uniform(1, 10), 0, "WMS")

    if not forced_happy and rng.random() < EARLY_CANCEL_PROB:
        tl.add("Cancelled", rng.uniform(30, 300), 0, "CUSTOMER-SERVICE")
        return case

    # warehouse
    picker = f"{wh}-PICKER-{rng.randint(1, 5):02d}"
    tl.add(
        "Picking",
        _lognormal_minutes(rng, 120) * promo * express + delay("Picking"),
        rng.uniform(10, 30),
        picker,
    )
    if repick:  # GT-E5
        tl.add(
            "Picking",
            rng.uniform(15, 60),
            rng.uniform(10, 30),
            f"{wh}-PICKER-{rng.randint(1, 5):02d}",
        )

    tl.add(
        "Packing",
        _lognormal_minutes(rng, PACKING_WAIT_MEDIAN_MIN[wh]) * promo * express
        + delay("Packing"),
        rng.uniform(10, 20),
        f"{wh}-PACKER-{rng.randint(1, 4):02d}",
    )
    tl.add("Ready to Ship", rng.uniform(5, 30), 0, "WMS")
    tl.add(
        "Handed to Carrier",
        _lognormal_minutes(rng, 240) * promo + delay("Handed to Carrier"),
        0,
        f"{carrier}-HUB",
    )
    if violate_payment_order:  # GT-E3: payment confirmed only after hand-over
        tl.add(
            "Payment Confirmed",
            rng.uniform(10, 90),
            rng.uniform(0, 2),
            "PAYMENT-SERVICE",
        )

    # last mile
    driver = f"{carrier}-DRV-{rng.randint(1, 8):02d}"
    tl.add(
        "Out for Delivery",
        _lognormal_minutes(rng, 14 * 60, 0.3) * express + delay("Out for Delivery"),
        0,
        driver,
    )
    for attempt in range(1, MAX_ATTEMPTS + 1):
        fails = (
            first_attempt_fails
            if attempt == 1
            else rng.random() < FAILED_ATTEMPT_PROB[carrier]
        )
        if fails:  # GT-E2
            tl.add("Delivery Attempt Failed", rng.uniform(120, 480), 0, driver)
            if attempt == MAX_ATTEMPTS:
                if forced_happy:
                    break  # keep injected cases on the delivered path
                tl.add("Returned", rng.uniform(24 * 60, 3 * 24 * 60), 0, "RETURNS-DESK")
                return case
            tl.add("Out for Delivery", _lognormal_minutes(rng, 20 * 60, 0.2), 0, driver)
        else:
            break
    tl.add("Delivered", rng.uniform(60, 360), 0, driver)

    if not forced_happy and rng.random() < RETURN_PROB:
        tl.add("Returned", rng.uniform(2 * 24 * 60, 7 * 24 * 60), 0, "RETURNS-DESK")
    return case


def _cycle_hours(case: Case) -> float:
    return (case.events[-1].end - case.events[0].start).total_seconds() / 3600


def _quota(
    rng: random.Random,
    groups: dict[str, list[int]],
    rate: dict[str, float],
    default: float,
) -> set[int]:
    """Pick exactly round(rate * group size) members of each group.

    Using quotas instead of independent coin flips keeps the embedded effect
    visible even in small datasets (200 cases), so the ground truth is stable.
    """
    out: set[int] = set()
    for key, members in sorted(groups.items()):
        k = round(rate.get(key, default) * len(members))
        out.update(rng.sample(members, k))
    return out


def generate(n_cases: int, seed: int) -> tuple[list[Case], dict[str, Any]]:
    """Simulate `n_cases` orders. Deterministic for a given (n_cases, seed)."""
    master = random.Random(seed)
    arrivals = _arrival_times(master, n_cases)
    case_ids = [f"ORD-{i:05d}" for i in range(1, n_cases + 1)]
    case_seeds = [master.randrange(2**32) for _ in range(n_cases)]
    attrs = [_case_attrs(master) for _ in range(n_cases)]

    by_carrier: dict[str, list[int]] = defaultdict(list)
    by_category: dict[str, list[int]] = defaultdict(list)
    for i, a in enumerate(attrs):
        by_carrier[a["shipping_provider"]].append(i)
        by_category[a["product_category"]].append(i)
    fail_idx = _quota(master, by_carrier, FAILED_ATTEMPT_PROB, 0.0)  # GT-E2
    repick_idx = _quota(master, by_category, REPICK_PROB, REPICK_PROB_DEFAULT)  # GT-E5

    n_e3 = max(1, round(n_cases * PAY_BEFORE_SHIP_VIOLATION_RATE))
    n_e4 = max(1, round(n_cases * LONG_CYCLE_RATE))
    picked = master.sample(range(n_cases), n_e3 + n_e4)
    e3_idx, e4_idx = set(picked[:n_e3]), set(picked[n_e3:])

    def sim(i: int, extra_delay_min: float = 0.0) -> Case:
        return _simulate_case(
            random.Random(case_seeds[i]),
            case_ids[i],
            arrivals[i],
            attrs[i],
            first_attempt_fails=i in fail_idx,
            repick=i in repick_idx,
            violate_payment_order=i in e3_idx,
            extra_delay_min=extra_delay_min,
        )

    # pass 1: everything except the long-cycle anomalies
    cases = [sim(i) for i in range(n_cases)]
    for i in e3_idx:
        cases[i].injected.append("GT-E3")

    # pass 2: GT-E4, stretch chosen cases to 6-9x the median delivered cycle time
    completed = [_cycle_hours(c) for c in cases if c.events[-1].activity == "Delivered"]
    median_h = statistics.median(completed)
    for i in sorted(e4_idx):
        base_h = _cycle_hours(sim(i, extra_delay_min=1.0))
        target_h = median_h * random.Random(case_seeds[i]).uniform(
            *LONG_CYCLE_MULTIPLIER
        )
        cases[i] = sim(i, extra_delay_min=max(60.0, (target_h - base_h) * 60))
        cases[i].injected.append("GT-E4")

    meta = {"median_cycle_hours_before_e4": round(median_h, 2)}
    return cases, meta


# --- output -----------------------------------------------------------------


def load_aliases(config_path: Path) -> dict[str, list[str]]:
    import yaml

    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    return {a["name"]: list(a.get("aliases") or []) for a in cfg["activities"]}


def to_rows(
    cases: list[Case], aliases: dict[str, list[str]], alias_rate: float, seed: int
) -> list[dict[str, Any]]:
    """Flatten cases into source-format CSV rows.

    A fraction `alias_rate` of events uses a raw alias (e.g. `packed` instead of
    `Packing`) so that activity normalization (DQ-06, mapping coverage) is exercised.
    """
    rng = random.Random(seed + 1)
    rows = []
    n = 0
    for c in cases:
        for ev in c.events:
            n += 1
            name = ev.activity
            if aliases.get(name) and rng.random() < alias_rate:
                name = rng.choice(aliases[name])
            rows.append(
                {
                    "source_event_id": f"SRC-{n:07d}",
                    "order_id": c.case_id,
                    "event_name": name,
                    "event_start": ev.start.isoformat(timespec="seconds"),
                    "event_end": ev.end.isoformat(timespec="seconds"),
                    "handled_by": ev.resource,
                    **c.attrs,
                }
            )
    return rows


def write_csv(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)


def _first(case: Case, activity: str) -> RawEvent | None:
    return next((e for e in case.events if e.activity == activity), None)


def measure(cases: list[Case]) -> dict[str, Any]:
    """Statistics of the generated log, per ground-truth item (what was actually produced)."""
    # GT-E1: median wait before (first) Packing, per warehouse
    pack_wait: dict[str, list[float]] = defaultdict(list)
    promo_wait: dict[str, list[float]] = {"promo_week": [], "other_days": []}
    for c in cases:
        acts = [e.activity for e in c.events]
        if "Packing" in acts:
            i = acts.index("Packing")
            w = (c.events[i].start - c.events[i - 1].end).total_seconds() / 60
            pack_wait[c.attrs["warehouse_id"]].append(w)
            promo_wait[
                "promo_week" if _is_promo(c.placed_at.date()) else "other_days"
            ].append(w)
    e1 = {wh: round(statistics.median(v), 1) for wh, v in sorted(pack_wait.items())}

    # GT-E2: % of shipped cases with >=1 failed attempt, per carrier
    shipped: Counter[str] = Counter()
    failed: Counter[str] = Counter()
    for c in cases:
        acts = {e.activity for e in c.events}
        if "Out for Delivery" in acts:
            shipped[c.attrs["shipping_provider"]] += 1
            failed[c.attrs["shipping_provider"]] += "Delivery Attempt Failed" in acts
    e2 = {k: round(100 * failed[k] / shipped[k], 1) for k in sorted(shipped)}

    # GT-E4: cycle-time ratio vs median of delivered cases
    delivered = [c for c in cases if _first(c, "Delivered")]
    med = statistics.median(_cycle_hours(c) for c in delivered)
    over_5x = sorted(c.case_id for c in cases if _cycle_hours(c) > 5 * med)

    # GT-E5: % of picked cases with re-picking, fragile vs other
    pick = {"fragile": [0, 0], "other": [0, 0]}
    for c in cases:
        n_pick = sum(e.activity == "Picking" for e in c.events)
        if n_pick:
            k = "fragile" if c.attrs["product_category"] == "fragile" else "other"
            pick[k][0] += 1
            pick[k][1] += n_pick > 1
    e5 = {k: round(100 * v[1] / v[0], 1) if v[0] else None for k, v in pick.items()}

    # GT-E6: orders per day, promo week vs rest; median packing wait promo vs rest
    promo_n = sum(_is_promo(c.placed_at.date()) for c in cases)
    promo_days = (PROMO_END - PROMO_START).days
    other_days = (PERIOD_END - PERIOD_START).days - promo_days

    return {
        "GT-E1_median_packing_wait_min_by_warehouse": e1,
        "GT-E2_failed_delivery_pct_by_carrier": e2,
        "GT-E4_median_cycle_hours_delivered": round(med, 2),
        "GT-E4_cases_over_5x_median": over_5x,
        "GT-E5_repick_pct": e5,
        "GT-E6_orders_per_day": {
            "promo_week": round(promo_n / promo_days, 2),
            "other_days": round((len(cases) - promo_n) / other_days, 2),
        },
        "GT-E6_median_packing_wait_min": {
            k: round(statistics.median(v), 1) for k, v in promo_wait.items() if v
        },
        "n_cases": len(cases),
        "n_events": sum(len(c.events) for c in cases),
        "end_activity_counts": dict(Counter(c.events[-1].activity for c in cases)),
    }


def build_ground_truth(
    cases: list[Case], seed: int, meta: dict[str, Any]
) -> dict[str, Any]:
    by_gt: dict[str, list[str]] = defaultdict(list)
    for c in cases:
        for g in c.injected:
            by_gt[g].append(c.case_id)
    return {
        "note": "SIMULATED data generated by scripts/generate_ecommerce_data.py. Not real orders.",
        "seed": seed,
        "period_local": [PERIOD_START.isoformat(), PERIOD_END.isoformat()],
        "source_timezone": "Asia/Bangkok",
        "problems": {
            "GT-E1": {
                "description": "WH-B waits ~3x longer before Packing than other warehouses",
                "parameter": {"packing_wait_median_min": PACKING_WAIT_MEDIAN_MIN},
            },
            "GT-E2": {
                "description": "CARRIER-C has ~15% Delivery Attempt Failed, others ~3%",
                "parameter": {"failed_attempt_prob_per_attempt": FAILED_ATTEMPT_PROB},
            },
            "GT-E3": {
                "description": "Handed to Carrier before Payment Confirmed (rule pay_before_ship)",
                "case_ids": by_gt["GT-E3"],
            },
            "GT-E4": {
                "description": "Cycle time > 5x the median (injected delay at one step)",
                "case_ids": by_gt["GT-E4"],
                "parameter": {"multiplier_range": LONG_CYCLE_MULTIPLIER, **meta},
            },
            "GT-E5": {
                "description": "Re-picking much more frequent for product_category=fragile",
                "parameter": {
                    "repick_prob": {**REPICK_PROB, "default": REPICK_PROB_DEFAULT}
                },
            },
            "GT-E6": {
                "description": "11.11 promotion week: ~3x orders per day and longer waits",
                "parameter": {
                    "promo_week_local": [
                        PROMO_START.isoformat(),
                        PROMO_END.isoformat(),
                    ],
                    "volume_factor": PROMO_VOLUME_FACTOR,
                    "wait_factor": PROMO_WAIT_FACTOR,
                },
            },
        },
        "measured": measure(cases),
    }


# --- validation against the universal Event schema ---------------------------


def _event_model() -> type:
    """Use the project's Event model if present, else the draft from docs/DataModel.md."""
    backend = REPO_ROOT / "backend"
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    try:
        from core.event_schema import Event  # type: ignore[import-not-found]

        return Event
    except ImportError:
        pass

    from typing import Literal

    from pydantic import BaseModel, Field, model_validator

    class Event(BaseModel):  # mirror of docs/DataModel.md section 1
        case_id: str = Field(min_length=1)
        activity: str = Field(min_length=1)
        timestamp: datetime
        event_end_time: datetime | None = None
        lifecycle: Literal["start", "complete"] | None = None
        resource_id: str | None = None
        resource_type: str | None = None
        attributes: dict[str, Any] = {}

        @model_validator(mode="after")
        def check_times(self) -> Event:
            if self.timestamp.tzinfo is None:
                raise ValueError("timestamp must be timezone-aware")
            if self.event_end_time and self.event_end_time < self.timestamp:
                raise ValueError("event_end_time must not be before timestamp")
            return self

    return Event


def validate_csv(csv_path: Path, config_path: Path) -> dict[str, Any]:
    """Map raw CSV rows through the domain config and validate each as an Event.

    Returns a small report; raises ValueError if any row fails.
    """
    import yaml

    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    fm = cfg["field_mapping"]
    alias_to_name = {}
    for a in cfg["activities"]:
        alias_to_name[a["name"]] = a["name"]
        for al in a.get("aliases") or []:
            alias_to_name[al] = a["name"]
    attr_names = [a["name"] for a in cfg["case_attributes"]]
    Event = _event_model()

    errors: list[str] = []
    unmapped: Counter[str] = Counter()
    n = 0
    with csv_path.open(encoding="utf-8") as f:
        for lineno, row in enumerate(csv.DictReader(f), start=2):
            n += 1
            raw = row[fm["activity"]]
            if raw not in alias_to_name:
                unmapped[raw] += 1
            try:
                Event(
                    case_id=row[fm["case_id"]],
                    activity=alias_to_name.get(raw, f"UNMAPPED:{raw}"),
                    timestamp=datetime.fromisoformat(row[fm["timestamp"]]),
                    event_end_time=datetime.fromisoformat(row[fm["event_end_time"]]),
                    resource_id=row[fm["resource_id"]],
                    attributes={k: row[k] for k in attr_names},
                )
            except Exception as exc:  # noqa: BLE001 - collect every failing row
                errors.append(f"line {lineno}: {exc}")
    report = {"rows": n, "errors": len(errors), "unmapped_activities": dict(unmapped)}
    if errors or unmapped:
        raise ValueError(f"validation failed: {report}; first errors: {errors[:5]}")
    return report


# --- CLI ----------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument(
        "--cases", type=int, default=200, help="number of orders (default 200)"
    )
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output directory")
    p.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    p.add_argument(
        "--alias-rate",
        type=float,
        default=0.05,
        help="share of events written with a raw alias name",
    )
    p.add_argument(
        "--validate",
        action="store_true",
        help="validate the CSV against the Event schema afterwards",
    )
    args = p.parse_args(argv)

    if args.cases < 50:
        p.error("--cases must be at least 50 so every ground-truth problem appears")

    cases, meta = generate(args.cases, args.seed)
    rows = to_rows(cases, load_aliases(args.config), args.alias_rate, args.seed)
    csv_path = args.out / CSV_NAME
    write_csv(rows, csv_path)
    gt = build_ground_truth(cases, args.seed, meta)
    (args.out / GT_NAME).write_text(
        json.dumps(gt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"wrote {len(rows)} events for {len(cases)} cases to {csv_path}")
    print(json.dumps(gt["measured"], indent=2, ensure_ascii=False))
    if args.validate:
        print("validation:", validate_csv(csv_path, args.config))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
