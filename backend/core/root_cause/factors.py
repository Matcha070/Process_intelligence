"""Root-cause support: compare case groups and rank candidate factors.

Everything here measures *association* between case attributes and a per-case
outcome. It never proves cause (rule R5): results say "related to" / "may
contribute", and every result carries that assumption.

Pure functions: they take an event log, a case-attribute table (indexed by
case_id) and plain parameters, and return ``AnalysisResult``. Which attributes
and outcomes exist comes from the data and the domain config (rule R1).
"""

from __future__ import annotations

import math
from typing import Any

import pandas as pd
from scipy import stats

from core import event_log as el
from core.analysis_result import MAX_EVIDENCE_CASES, AnalysisResult
from core.analytics.timing import CYCLE_HOURS, WAITING_HOURS, case_table
from core.process_discovery._common import ordered, period, r3

ASSOCIATION_NOTE = (
    "results show association between attributes and the outcome, not cause; "
    "other factors may explain the difference"
)
MIN_GROUP_CASES = 10
SIGNIFICANCE = 0.05
MIN_CASES_FOR_CONFIDENCE = 30
MAX_CATEGORY_VALUES = 30
MAX_VALUES_SHOWN = 5


def _attrs(case_attributes: pd.DataFrame | None, case_ids: pd.Index) -> pd.DataFrame:
    if case_attributes is None:
        return pd.DataFrame(index=case_ids)
    attrs = case_attributes.copy()
    attrs.index = attrs.index.astype(str)
    return attrs.reindex(case_ids)


def _is_numeric(series: pd.Series) -> bool:
    values = pd.to_numeric(series.dropna(), errors="coerce")
    return len(values) > 0 and values.notna().all() and series.dropna().nunique() > 10


def _p(value: float) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return float(f"{value:.3g}")


def _cramers_v(table: pd.DataFrame) -> tuple[float, float]:
    """Cramér's V and chi-square p-value of a contingency table."""
    if table.shape[0] < 2 or table.shape[1] < 2:
        return 0.0, 1.0
    chi2, p, _, _ = stats.chi2_contingency(table.to_numpy())
    n = table.to_numpy().sum()
    k = min(table.shape) - 1
    return (math.sqrt(chi2 / (n * k)) if n and k else 0.0), float(p)


def analyze_candidate_factors(
    outcome: pd.Series,
    case_attributes: pd.DataFrame | None,
    *,
    attributes: list[str] | None = None,
    outcome_definition: str = "problem case",
    min_group_cases: int = MIN_GROUP_CASES,
    period_span: tuple[Any, Any] | None = None,
    extra_assumptions: list[str] | None = None,
    extra_warnings: list[str] | None = None,
) -> AnalysisResult:
    """Rank case attributes by how strongly they are associated with ``outcome``.

    ``outcome`` is a bool Series indexed by case_id (True = problem case).
    Categorical attributes: problem rate per value vs the rest of the cases
    (rate ratio), Cramér's V and a chi-square test. Numeric attributes: median
    in problem vs other cases, rank-biserial correlation and a Mann-Whitney U
    test. Factors with p < 0.05 come first, each group sorted by effect size
    (Cramér's V or |rank-biserial|). No correction for multiple testing.
    """
    outcome = outcome.astype(bool)
    outcome.index = outcome.index.astype(str)
    n_cases = int(len(outcome))
    n_problem = int(outcome.sum())
    attrs = _attrs(case_attributes, outcome.index)
    names = attributes or [c for c in attrs.columns]
    warnings = list(extra_warnings or [])
    assumptions = [ASSOCIATION_NOTE, f"outcome: {outcome_definition}"]
    assumptions += list(extra_assumptions or [])
    assumptions.append("p-values are not corrected for testing several attributes")
    assumptions.append(f"attribute values with fewer than {min_group_cases} cases are not ranked")
    base_rate = n_problem / n_cases if n_cases else float("nan")

    factors: list[dict[str, Any]] = []
    for name in names:
        if name not in attrs.columns:
            warnings.append(f"case attribute '{name}' not found")
            continue
        col = attrs[name]
        if col.isna().all():
            continue
        if _is_numeric(col):
            x = pd.to_numeric(col, errors="coerce")
            a, b = x[outcome].dropna(), x[~outcome].dropna()
            if len(a) < min_group_cases or len(b) < min_group_cases:
                continue
            u, p = stats.mannwhitneyu(a, b, alternative="two-sided")
            effect = 1 - 2 * u / (len(a) * len(b))  # rank-biserial (sign: a > b is negative)
            factors.append(
                {
                    "attribute": name,
                    "kind": "numeric",
                    "effect_size": r3(abs(effect)),
                    "effect_measure": "|rank-biserial correlation|",
                    "p_value": _p(p),
                    "test": "Mann-Whitney U",
                    "median_in_problem_cases": r3(float(a.median())),
                    "median_in_other_cases": r3(float(b.median())),
                    "n_problem_cases": int(len(a)),
                    "n_other_cases": int(len(b)),
                }
            )
            continue

        key = col.fillna("(missing)").astype(str)
        if key.nunique() > MAX_CATEGORY_VALUES:
            warnings.append(f"'{name}' has more than {MAX_CATEGORY_VALUES} values; skipped")
            continue
        table = pd.crosstab(key, outcome)
        table = table[table.sum(axis=1) >= min_group_cases]
        if len(table) < 2:
            continue
        v, p = _cramers_v(table)
        values = []
        for value, row in table.iterrows():
            n_val = int(row.sum())
            bad = int(row.get(True, 0))
            rest_n = n_cases - n_val
            rest_bad = n_problem - bad
            rate = bad / n_val
            rest_rate = rest_bad / rest_n if rest_n else float("nan")
            ratio = rate / rest_rate if rest_rate else (math.inf if rate else 1.0)
            values.append(
                {
                    "value": value,
                    "n_cases": n_val,
                    "n_problem_cases": bad,
                    "problem_rate_pct": r3(100 * rate),
                    "rest_problem_rate_pct": r3(100 * rest_rate),
                    "rate_ratio": r3(ratio) if math.isfinite(ratio) else None,
                }
            )
        values.sort(key=lambda r: -r["problem_rate_pct"])
        factors.append(
            {
                "attribute": name,
                "kind": "category",
                "effect_size": r3(v),
                "effect_measure": "Cramér's V",
                "p_value": _p(p),
                "test": "chi-square test of independence",
                "top_values": values[:MAX_VALUES_SHOWN],
            }
        )

    # Statistically significant factors first (p < SIGNIFICANCE), then by effect size.
    factors.sort(
        key=lambda f: (
            not (f["p_value"] is not None and f["p_value"] < SIGNIFICANCE),
            -(f["effect_size"] or 0),
        )
    )
    for f in factors:
        f["significant"] = f["p_value"] is not None and f["p_value"] < SIGNIFICANCE
    for rank, f in enumerate(factors, start=1):
        f["rank"] = rank
    if n_cases < MIN_CASES_FOR_CONFIDENCE:
        warnings.append(f"only {n_cases} cases measured: results are not reliable")
    if 0 < n_problem < MIN_CASES_FOR_CONFIDENCE:
        warnings.append(f"only {n_problem} problem cases: treat the ranking as a lead to check")
    if n_problem == 0 or n_problem == n_cases:
        warnings.append("every case has the same outcome: no factor can be measured")
        factors = []

    evidence: list[str] = []
    if factors and factors[0]["kind"] == "category":
        top_value = factors[0]["top_values"][0]["value"]
        col = attrs[factors[0]["attribute"]].fillna("(missing)").astype(str)
        evidence = outcome[(col == top_value) & outcome].index.tolist()[:MAX_EVIDENCE_CASES]
    elif n_problem:
        evidence = outcome[outcome].index.tolist()[:MAX_EVIDENCE_CASES]

    return AnalysisResult(
        value={
            "outcome_definition": outcome_definition,
            "n_problem_cases": n_problem,
            "problem_rate_pct": r3(100 * base_rate) if n_cases else None,
            "factors": factors,
        },
        method=(
            "association of each case attribute with the problem outcome: chi-square + "
            "Cramér's V for categories, Mann-Whitney U + rank-biserial for numbers"
        ),
        n_cases=n_cases,
        period=period_span,
        filters={"attributes": attributes},
        assumptions=assumptions,
        warnings=warnings,
        evidence_case_ids=evidence,
    )


def _select(attrs: pd.DataFrame, where: dict[str, Any]) -> tuple[pd.Series, list[str]]:
    mask = pd.Series(True, index=attrs.index)
    problems = []
    for name, wanted in where.items():
        if name not in attrs.columns:
            problems.append(f"case attribute '{name}' not found")
            mask &= False
            continue
        allowed = wanted if isinstance(wanted, list) else [wanted]
        mask &= attrs[name].astype(str).isin([str(v) for v in allowed])
    return mask, problems


def compare_case_groups(
    events: pd.DataFrame,
    case_attributes: pd.DataFrame | None,
    group_a: dict[str, Any],
    group_b: dict[str, Any] | None = None,
) -> AnalysisResult:
    """Compare two groups of cases (selected by case attributes) on time metrics.

    ``group_b`` None means "all other cases". Metrics: cycle time and waiting
    time per case (median, mean, p90) and events per case, with a Mann-Whitney
    U test for the time metrics.
    """
    df = ordered(events)
    df[el.CASE_ID] = df[el.CASE_ID].astype(str)
    cases = case_table(df)
    cases.index = cases.index.astype(str)
    attrs = _attrs(case_attributes, cases.index)
    in_a, warn_a = _select(attrs, group_a)
    if group_b:
        in_b, warn_b = _select(attrs, group_b)
    else:
        in_b, warn_b = ~in_a, []
    overlap = int((in_a & in_b).sum())
    warnings = warn_a + warn_b
    if overlap:
        warnings.append(f"{overlap} cases are in both groups")

    groups = {"a": cases[in_a], "b": cases[in_b]}
    metrics: dict[str, Any] = {}
    for metric in (CYCLE_HOURS, WAITING_HOURS):
        row: dict[str, Any] = {}
        for g, part in groups.items():
            s = part[metric].dropna().astype(float)
            row[g] = {
                "median": r3(float(s.median())) if len(s) else None,
                "mean": r3(float(s.mean())) if len(s) else None,
                "p90": r3(float(s.quantile(0.9))) if len(s) else None,
            }
        a, b = groups["a"][metric].dropna(), groups["b"][metric].dropna()
        if len(a) >= 2 and len(b) >= 2:
            _, p = stats.mannwhitneyu(a.astype(float), b.astype(float), alternative="two-sided")
            row["p_value"] = _p(p)
            row["test"] = "Mann-Whitney U"
        metrics[metric] = row
    metrics["events_per_case"] = {
        g: {"mean": r3(float(part["n_events"].mean())) if len(part) else None}
        for g, part in groups.items()
    }

    n_a, n_b = int(len(groups["a"])), int(len(groups["b"]))
    for g, n in (("a", n_a), ("b", n_b)):
        if n == 0:
            warnings.append(f"group {g} has no cases")
        elif n < MIN_CASES_FOR_CONFIDENCE:
            warnings.append(f"group {g} has only {n} cases: differences are not reliable")

    slow_a = groups["a"].sort_values(CYCLE_HOURS, ascending=False)
    evidence = slow_a.index.tolist()[:MAX_EVIDENCE_CASES]
    return AnalysisResult(
        value={
            "group_a": {"filter": group_a, "n_cases": n_a},
            "group_b": {"filter": group_b or "all other cases", "n_cases": n_b},
            "metrics": metrics,
            "unit": "hours",
        },
        method="compare per-case cycle and waiting time of two case groups (Mann-Whitney U)",
        n_cases=n_a + n_b - overlap,
        period=period(df),
        filters={"group_a": group_a, "group_b": group_b},
        assumptions=[ASSOCIATION_NOTE, "cycle time = last event end - first event start"],
        warnings=warnings,
        evidence_case_ids=evidence,
    )


__all__ = ["analyze_candidate_factors", "compare_case_groups"]
