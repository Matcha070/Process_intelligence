"""Generate a synthetic Banking Loan Approval event log with known problems.

All data produced here is SIMULATED (CLAUDE.md rule R7). No real applicants,
loans or bank staff.

This is the second domain (Phase 6). It exists to prove that backend/core/ needs
no change for a new domain: only backend/domain_config/banking/loan_approval.yaml
and this data. The log embeds the Banking ground truth from docs/Evaluation.md:

    GT-B1  Branch BR-07 takes ~3x longer in Manual Review (wait and work)
    GT-B2  ~0.5% of cases: the credit assessor is also the approver (four-eyes)
    GT-B3  Document Verification is repeated far more often for channel=online

Outputs (in --out, default datasets/banking/):
    loan_events.csv     raw source-format event log (columns per the domain
                        config field_mapping; local Asia/Bangkok timestamps)
    ground_truth.json   which cases carry which injected problem, plus the
                        measured statistics of this particular run

Usage:
    python scripts/generate_banking_data.py --cases 200
    python scripts/generate_banking_data.py --cases 2000 --seed 7 --out /tmp/big
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = REPO_ROOT / "backend" / "domain_config" / "banking" / "loan_approval.yaml"
DEFAULT_OUT = REPO_ROOT / "datasets" / "banking"
CSV_NAME = "loan_events.csv"
GT_NAME = "ground_truth.json"

TZ = ZoneInfo("Asia/Bangkok")

# --- simulation parameters (the ground truth lives here) -------------------

PERIOD_START = date(2026, 10, 1)
PERIOD_END = date(2026, 12, 1)  # exclusive

BRANCHES = {"BR-01": 0.2, "BR-03": 0.2, "BR-05": 0.2, "BR-07": 0.2, "BR-09": 0.2}
SLOW_BRANCH = "BR-07"  # GT-B1
MANUAL_REVIEW_WAIT_MEDIAN_H = {SLOW_BRANCH: 24.0}  # GT-B1 (others: default)
MANUAL_REVIEW_WAIT_MEDIAN_H_DEFAULT = 8.0
MANUAL_REVIEW_WORK_MEDIAN_H = {SLOW_BRANCH: 9.0}  # GT-B1
MANUAL_REVIEW_WORK_MEDIAN_H_DEFAULT = 3.0

CHANNELS = {"online": 0.40, "branch": 0.45, "agent": 0.15}
DOC_REWORK_RATE = {"online": 0.30}  # GT-B3, exact quota per channel
DOC_REWORK_RATE_DEFAULT = 0.06

FOUR_EYES_VIOLATION_RATE = 0.005  # GT-B2 (at least one case)

PRODUCTS = {"personal": 0.45, "auto": 0.25, "home": 0.20, "sme": 0.10}
AMOUNT_MEDIAN_THB = {"personal": 150_000, "auto": 600_000, "home": 2_500_000, "sme": 1_200_000}
MANUAL_REVIEW_OVER_THB = 1_000_000  # big loans always get a Manual Review
MANUAL_REVIEW_PROB_SMALL = 0.25
REJECT_PROB = 0.15
REJECT_PROB_AFTER_REVIEW = 0.25

ASSESSORS = [f"CA-{i:02d}" for i in range(1, 6)]
APPROVERS = [f"AP-{i:02d}" for i in range(1, 4)]
DOC_OFFICERS = [f"DOC-{i:02d}" for i in range(1, 5)]
CONTRACT_OFFICERS = [f"CT-{i:02d}" for i in range(1, 4)]

ALIAS_SHARE = 0.05  # share of raw step names written as an alias

CASE_ATTRIBUTES = ["loan_amount", "loan_product", "branch", "channel"]
CSV_COLUMNS = [
    "source_event_id",
    "application_no",
    "step",
    "started_at",
    "finished_at",
    "officer_id",
    *CASE_ATTRIBUTES,
]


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
    submitted_at: datetime
    attrs: dict[str, Any]
    events: list[RawEvent] = field(default_factory=list)
    injected: list[str] = field(default_factory=list)


def _pick(rng: random.Random, weights: dict[str, float]) -> str:
    return rng.choices(list(weights), weights=list(weights.values()))[0]


def _lognormal(rng: random.Random, median: float, sigma: float = 0.5) -> float:
    return rng.lognormvariate(math.log(median), sigma)


def _arrival_times(rng: random.Random, n: int) -> list[datetime]:
    days = [PERIOD_START + timedelta(days=i) for i in range((PERIOD_END - PERIOD_START).days)]
    hours = list(range(24))
    hour_w = [0.1] * 8 + [1.0] * 9 + [0.6] * 5 + [0.1] * 2  # office hours, online evenings
    out = []
    for _ in range(n):
        d = rng.choice(days)
        h = rng.choices(hours, weights=hour_w)[0]
        out.append(datetime(d.year, d.month, d.day, h, rng.randrange(60), rng.randrange(60),
                            tzinfo=TZ))  # fmt: skip
    return sorted(out)


def _case_attrs(rng: random.Random) -> dict[str, Any]:
    product = _pick(rng, PRODUCTS)
    return {
        "loan_amount": round(_lognormal(rng, AMOUNT_MEDIAN_THB[product], 0.4), -3),
        "loan_product": product,
        "branch": _pick(rng, BRANCHES),
        "channel": _pick(rng, CHANNELS),
    }


class _Timeline:
    """Appends events one after another; `t` is the end of the last event."""

    def __init__(self, case: Case) -> None:
        self.case = case
        self.t = case.submitted_at

    def add(self, activity: str, wait_h: float, work_h: float, resource: str) -> None:
        start = self.t + timedelta(hours=wait_h)
        end = start + timedelta(hours=work_h)
        self.case.events.append(RawEvent(activity, start, end, resource))
        self.t = end


def _simulate_case(
    rng: random.Random,
    case_id: str,
    submitted_at: datetime,
    attrs: dict[str, Any],
    *,
    doc_rework: bool = False,
    four_eyes_violation: bool = False,
) -> Case:
    case = Case(case_id, submitted_at, attrs)
    branch = attrs["branch"]
    tl = _Timeline(case)
    tl.add("Application Submitted", 0, 0, "SYS-PORTAL" if attrs["channel"] == "online" else
           f"{branch}-COUNTER")  # fmt: skip

    tl.add(
        "Document Verification", _lognormal(rng, 4), _lognormal(rng, 0.5), rng.choice(DOC_OFFICERS)
    )
    if doc_rework:  # GT-B3: documents incomplete, applicant re-submits
        tl.add("Document Verification", _lognormal(rng, 24), _lognormal(rng, 0.5),
               rng.choice(DOC_OFFICERS))  # fmt: skip

    assessor = rng.choice(ASSESSORS)
    tl.add("Credit Assessment", _lognormal(rng, 2), _lognormal(rng, 0.75), assessor)

    big = attrs["loan_amount"] > MANUAL_REVIEW_OVER_THB
    reviewed = big or rng.random() < MANUAL_REVIEW_PROB_SMALL
    if reviewed:  # GT-B1 lives in these two medians
        wait = MANUAL_REVIEW_WAIT_MEDIAN_H.get(branch, MANUAL_REVIEW_WAIT_MEDIAN_H_DEFAULT)
        work = MANUAL_REVIEW_WORK_MEDIAN_H.get(branch, MANUAL_REVIEW_WORK_MEDIAN_H_DEFAULT)
        tl.add("Manual Review", _lognormal(rng, wait), _lognormal(rng, work, 0.4),
               f"UW-{branch}-{rng.randint(1, 2)}")  # fmt: skip

    # GT-B2: the assessor also approves (breaks segregation of duties)
    approver = assessor if four_eyes_violation else rng.choice(APPROVERS)
    tl.add("Approval Decision", _lognormal(rng, 3), _lognormal(rng, 0.3), approver)

    reject_p = REJECT_PROB_AFTER_REVIEW if reviewed else REJECT_PROB
    if not four_eyes_violation and rng.random() < reject_p:
        tl.add("Rejected", rng.uniform(0.1, 1), 0, approver)
        return case

    tl.add(
        "Contract Preparation",
        _lognormal(rng, 20),
        _lognormal(rng, 1),
        rng.choice(CONTRACT_OFFICERS),
    )
    tl.add("Contract Signed", _lognormal(rng, 48, 0.6), rng.uniform(0.2, 0.6), f"{branch}-COUNTER")
    tl.add("Loan Disbursed", _lognormal(rng, 4), 0, "SYS-CORE-BANKING")
    return case


def _quota(
    rng: random.Random, groups: dict[str, list[int]], rate: dict[str, float], default: float
) -> set[int]:
    """Pick exactly round(rate * group size) members of each group (stable at 200 cases)."""
    out: set[int] = set()
    for key, members in sorted(groups.items()):
        k = round(rate.get(key, default) * len(members))
        out.update(rng.sample(members, k))
    return out


def generate(n_cases: int, seed: int) -> list[Case]:
    """Simulate `n_cases` applications. Deterministic for a given (n_cases, seed)."""
    master = random.Random(seed)
    arrivals = _arrival_times(master, n_cases)
    case_ids = [f"APP-{i:05d}" for i in range(1, n_cases + 1)]
    case_seeds = [master.randrange(2**32) for _ in range(n_cases)]
    attrs = [_case_attrs(master) for _ in range(n_cases)]

    by_channel: dict[str, list[int]] = defaultdict(list)
    for i, a in enumerate(attrs):
        by_channel[a["channel"]].append(i)
    rework_idx = _quota(master, by_channel, DOC_REWORK_RATE, DOC_REWORK_RATE_DEFAULT)
    n_b2 = max(1, round(n_cases * FOUR_EYES_VIOLATION_RATE))
    b2_idx = set(master.sample(range(n_cases), n_b2))

    cases = []
    for i in range(n_cases):
        c = _simulate_case(
            random.Random(case_seeds[i]),
            case_ids[i],
            arrivals[i],
            attrs[i],
            doc_rework=i in rework_idx,
            four_eyes_violation=i in b2_idx,
        )
        if i in b2_idx:
            c.injected.append("GT-B2")
        if i in rework_idx:
            c.injected.append("GT-B3")
        cases.append(c)
    return cases


# --- output -----------------------------------------------------------------


def load_aliases(config_path: Path) -> dict[str, list[str]]:
    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    return {a["name"]: list(a.get("aliases") or []) for a in cfg["activities"]}


def to_rows(cases: list[Case], aliases: dict[str, list[str]], seed: int) -> list[dict[str, Any]]:
    rng = random.Random(seed + 1)
    rows = []
    for case in cases:
        for ev in case.events:
            name = ev.activity
            if aliases.get(name) and rng.random() < ALIAS_SHARE:
                name = rng.choice(aliases[name])
            rows.append(
                {
                    "application_no": case.case_id,
                    "step": name,
                    "started_at": ev.start.isoformat(),
                    "finished_at": ev.end.isoformat(),
                    "officer_id": ev.resource,
                    **case.attrs,
                }
            )
    rows.sort(key=lambda r: (r["started_at"], r["application_no"]))
    for n, r in enumerate(rows, start=1):
        r["source_event_id"] = f"LSRC-{n:07d}"
    return rows


def write_csv(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)


def _rate(cases: list[Case], test) -> float:  # noqa: ANN001 - small local helper
    return round(100 * sum(1 for c in cases if test(c)) / len(cases), 2) if cases else 0.0


def measure(cases: list[Case]) -> dict[str, Any]:
    """Statistics of this exact file, computed independently of backend/core."""
    review_h: dict[str, list[float]] = defaultdict(list)
    for c in cases:
        for ev in c.events:
            if ev.activity == "Manual Review":
                review_h[c.attrs["branch"]].append((ev.end - ev.start).total_seconds() / 3600)
    by_channel: dict[str, list[Case]] = defaultdict(list)
    for c in cases:
        by_channel[c.attrs["channel"]].append(c)

    def repeated(c: Case) -> bool:
        return sum(ev.activity == "Document Verification" for ev in c.events) > 1

    return {
        "GT-B1_median_manual_review_hours_by_branch": {
            b: round(statistics.median(v), 2) for b, v in sorted(review_h.items())
        },
        "GT-B1_manual_reviews_by_branch": {b: len(v) for b, v in sorted(review_h.items())},
        "GT-B3_doc_rework_rate_pct_by_channel": {
            ch: _rate(cs, repeated) for ch, cs in sorted(by_channel.items())
        },
        "rejection_rate_pct": _rate(cases, lambda c: c.events[-1].activity == "Rejected"),
    }


def build_ground_truth(cases: list[Case], seed: int) -> dict[str, Any]:
    return {
        "dataset": "banking loan approval (SIMULATED)",
        "seed": seed,
        "n_cases": len(cases),
        "n_events": sum(len(c.events) for c in cases),
        "problems": {
            "GT-B1": {
                "description": f"{SLOW_BRANCH} Manual Review takes ~3x longer (wait and work)",
                "parameter": {
                    "wait_median_hours": {
                        SLOW_BRANCH: MANUAL_REVIEW_WAIT_MEDIAN_H[SLOW_BRANCH],
                        "other": MANUAL_REVIEW_WAIT_MEDIAN_H_DEFAULT,
                    },
                    "work_median_hours": {
                        SLOW_BRANCH: MANUAL_REVIEW_WORK_MEDIAN_H[SLOW_BRANCH],
                        "other": MANUAL_REVIEW_WORK_MEDIAN_H_DEFAULT,
                    },
                },  # fmt: skip
            },
            "GT-B2": {
                "description": "credit assessor is also the approver (segregation of duties)",
                "case_ids": sorted(c.case_id for c in cases if "GT-B2" in c.injected),
            },
            "GT-B3": {
                "description": "Document Verification repeated more often for online",
                "parameter": {"rework_rate": DOC_REWORK_RATE, "other": DOC_REWORK_RATE_DEFAULT},
                "case_ids": sorted(c.case_id for c in cases if "GT-B3" in c.injected),
            },
        },
        "measured": measure(cases),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--cases", type=int, default=200)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    args = p.parse_args(argv)
    if args.cases < 1:
        p.error("--cases must be >= 1")

    cases = generate(args.cases, args.seed)
    rows = to_rows(cases, load_aliases(args.config), args.seed)
    write_csv(rows, args.out / CSV_NAME)
    truth = build_ground_truth(cases, args.seed)
    (args.out / GT_NAME).write_text(
        json.dumps(truth, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"wrote {len(rows)} events for {len(cases)} cases to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
