"""Conformance checking: business rules plus the happy-path reference model.

Rule types (docs/DomainConfig.md section 3):
- must_precede: every case with ``then`` has a ``first`` before its first ``then``
- must_not_cooccur: no case contains two or more of ``activities``
- max_occurrences: ``activity`` occurs at most ``max`` times per case
- segregation_of_duties: no resource performs two of ``activities`` in a case
- max_duration: first ``from`` start -> end of first ``to`` is within ``max_duration``

Reference model (ADR-008): an ordered happy path. Each case is compared with it
and its deviations are named: unexpected activity, repeated step, skipped step
(a gap between the first and last happy-path step the case reached) and wrong
order.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pandas as pd

from core import event_log as el
from core.analysis_result import MAX_EVIDENCE_CASES, AnalysisResult
from core.config.analytics_config import (
    BusinessRule,
    MaxDurationRule,
    MaxOccurrencesRule,
    MustNotCooccurRule,
    MustPrecedeRule,
    ReferenceModel,
    SegregationOfDutiesRule,
    parse_duration,
)
from core.process_discovery._common import hours, ordered, period, r3

MAX_LISTED_CASES = 500
_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _first_pos(df: pd.DataFrame, activity: str) -> pd.Series:
    rows = df[df[el.ACTIVITY] == activity]
    return rows.groupby(el.CASE_ID)["_pos"].min()


def _violations(df: pd.DataFrame, rule: BusinessRule) -> tuple[dict[str, str], list[str]]:
    """Case id -> short reason, plus warnings."""
    out: dict[str, str] = {}
    warnings: list[str] = []
    if isinstance(rule, MustPrecedeRule):
        then = _first_pos(df, rule.then)
        first = _first_pos(df, rule.first).reindex(then.index)
        bad = then[first.isna() | (first > then)]
        for cid in bad.index:
            missing = pd.isna(first.get(cid))
            out[cid] = (
                f"'{rule.then}' without any '{rule.first}'"
                if missing
                else f"'{rule.then}' happened before '{rule.first}'"
            )
    elif isinstance(rule, MustNotCooccurRule):
        present = df[df[el.ACTIVITY].isin(rule.activities)].groupby(el.CASE_ID)[el.ACTIVITY]
        for cid, acts in present.unique().items():
            if len(acts) >= 2:
                out[cid] = "has " + " and ".join(f"'{a}'" for a in sorted(acts))
    elif isinstance(rule, MaxOccurrencesRule):
        counts = df[df[el.ACTIVITY] == rule.activity].groupby(el.CASE_ID).size()
        for cid, n in counts[counts > rule.max].items():
            out[cid] = f"'{rule.activity}' occurs {int(n)} times (max {rule.max})"
    elif isinstance(rule, SegregationOfDutiesRule):
        if el.RESOURCE not in df.columns or df[el.RESOURCE].isna().all():
            warnings.append(f"{rule.id}: no resource data, rule not checked")
        else:
            rows = df[df[el.ACTIVITY].isin(rule.activities) & df[el.RESOURCE].notna()]
            per = rows.groupby([el.CASE_ID, el.RESOURCE])[el.ACTIVITY].nunique()
            for cid, res in per[per >= 2].index:
                out.setdefault(cid, f"resource '{res}' did more than one of {rule.activities}")
    elif isinstance(rule, MaxDurationRule):
        limit = parse_duration(rule.max_duration).total_seconds() / 3600
        start = df[df[el.ACTIVITY] == rule.from_].groupby(el.CASE_ID)[el.TIMESTAMP].first()
        dst = df[df[el.ACTIVITY] == rule.to]
        finish = dst[el.END_TIME].fillna(dst[el.TIMESTAMP]).groupby(dst[el.CASE_ID]).first()
        took = hours(finish.reindex(start.index) - start).dropna()
        for cid, h in took[took > limit].items():
            out[cid] = f"'{rule.from_}' -> '{rule.to}' took {r3(h)} h (max {rule.max_duration})"
    return out, warnings


def _deviations(trace: list[str], path: list[str]) -> list[dict[str, Any]]:
    index = {a: i for i, a in enumerate(path)}
    devs: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for act in trace:
        if act not in index:
            devs.append({"type": "unexpected_activity", "activity": act})
        else:
            seen[act] = seen.get(act, 0) + 1
    for act, n in seen.items():
        if n > 1:
            devs.append({"type": "repeated_step", "activity": act, "count": n})
    reached = [index[a] for a in seen]
    if reached:
        for i in range(min(reached), max(reached) + 1):
            if path[i] not in seen:
                devs.append({"type": "skipped_step", "activity": path[i]})
    order = [index[a] for a in dict.fromkeys(a for a in trace if a in index)]
    for a, b in zip(order, order[1:], strict=False):
        if b < a:
            devs.append({"type": "wrong_order", "activity": path[b], "after": path[a]})
    return devs


def check_conformance(
    events: pd.DataFrame,
    rules: Sequence[BusinessRule],
    reference_model: ReferenceModel | None = None,
    *,
    rule_ids: Sequence[str] | None = None,
) -> AnalysisResult:
    df = ordered(events)
    df[el.CASE_ID] = df[el.CASE_ID].astype(str)
    df["_pos"] = range(len(df))
    n_cases = int(df[el.CASE_ID].nunique())
    selected = [r for r in rules if not rule_ids or r.id in rule_ids]
    warnings: list[str] = []
    if rule_ids:
        unknown = sorted(set(rule_ids) - {r.id for r in rules})
        if unknown:
            warnings.append(f"unknown rule ids ignored: {unknown}")

    rule_results = []
    violating: dict[str, int] = {}
    for rule in selected:
        bad, warns = _violations(df, rule)
        warnings += warns
        ids = sorted(bad)
        for cid in ids:
            violating[cid] = min(violating.get(cid, 9), _SEVERITY_ORDER[rule.severity])
        rule_results.append(
            {
                "rule_id": rule.id,
                "name": rule.name,
                "type": rule.type,
                "severity": rule.severity,
                "checked": not warns,
                "violations": len(ids),
                "violation_rate": r3(len(ids) / n_cases) if n_cases else None,
                "case_ids": ids[:MAX_LISTED_CASES],
                "examples": [{"case_id": c, "reason": bad[c]} for c in ids[:MAX_EVIDENCE_CASES]],
            }
        )
    rule_results.sort(key=lambda r: (_SEVERITY_ORDER[r["severity"]], -r["violations"]))

    model_result = None
    if reference_model is not None:
        model_result = _check_model(df, reference_model.happy_path)

    evidence = sorted(violating, key=lambda c: (violating[c], c))[:MAX_EVIDENCE_CASES]
    if not evidence and model_result:
        evidence = model_result["examples_case_ids"][:MAX_EVIDENCE_CASES]
    assumptions = [
        "events are ordered by start time within a case (ties keep file order)",
        "must_precede compares the first occurrence of each activity",
    ]
    if model_result:
        assumptions.append(
            "skipped step = a happy-path step missing between the first and last "
            "happy-path step the case reached (cases that stop early are not 'skipped')"
        )
    return AnalysisResult(
        value={
            "rules": rule_results,
            "cases_violating_rules": len(violating),
            "reference_model": model_result,
        },
        method="rule engine over each case's ordered trace + happy-path comparison",
        n_cases=n_cases,
        period=period(df),
        filters={"rule_ids": list(rule_ids) if rule_ids else None},
        assumptions=assumptions,
        warnings=warnings,
        evidence_case_ids=evidence,
    )


def _check_model(df: pd.DataFrame, path: list[str]) -> dict[str, Any]:
    traces = df.groupby(el.CASE_ID, sort=True)[el.ACTIVITY].apply(list)
    per_type: dict[str, int] = {}
    per_activity: dict[tuple[str, str], int] = {}
    deviating: list[tuple[str, int]] = []
    for cid, trace in traces.items():
        devs = _deviations(trace, path)
        if devs:
            deviating.append((str(cid), len(devs)))
        for d in devs:
            per_type[d["type"]] = per_type.get(d["type"], 0) + 1
            key = (d["type"], d["activity"])
            per_activity[key] = per_activity.get(key, 0) + 1
    n = len(traces)
    deviating.sort(key=lambda x: (-x[1], x[0]))
    top = sorted(per_activity.items(), key=lambda kv: -kv[1])[:20]
    return {
        "happy_path": path,
        "conforming_cases": n - len(deviating),
        "conformance_rate": r3((n - len(deviating)) / n) if n else None,
        "deviations_by_type": per_type,
        "top_deviations": [{"type": t, "activity": a, "cases": c} for (t, a), c in top],
        "examples_case_ids": [c for c, _ in deviating[:MAX_EVIDENCE_CASES]],
    }
