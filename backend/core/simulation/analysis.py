"""Scenario comparison and sensitivity analysis (Phase 5, ADR-017).

Every function returns an ``AnalysisResult`` whose assumptions always say the
numbers are estimates from a model (rule R6). Replications use common random
numbers: replication ``r`` draws the same cases for the baseline and for every
scenario, so differences come from the changes, not from sampling.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from core import event_log as el
from core.analysis_result import MAX_EVIDENCE_CASES, AnalysisResult
from core.analytics.kpi import TIME_BASED_KPI_TYPES, kpi_values_by_case_group
from core.config.analytics_config import KpiDefinition
from core.process_discovery._common import r3
from core.simulation.engine import ReplicationOutput, simulate_replication
from core.simulation.model import (
    CompiledScenario,
    Scenario,
    SimulationModel,
    compile_scenario,
)

BASELINE = "baseline"
DEFAULT_REPLICATIONS = 30
DEFAULT_SEED = 42
DEFAULT_TOLERANCE_PCT = 10.0
LOW_UTILIZATION = 0.05

BASE_ASSUMPTIONS = [
    "results are ESTIMATES from a simulation model, not forecasts or measured outcomes",
    "trace-driven model: each simulated case copies the path, waits and service times of an "
    "observed case drawn at random (bootstrap); the share of each path does not change",
    "arrivals replay the observed arrival times (an arrival_rate change compresses or "
    "stretches them)",
    "the wait observed before a step is kept as a delay not caused by the modelled resources; "
    "queueing for a resource comes on top, so capacity changes only shorten that queue",
    "capacity = number of distinct resources seen doing the activity, all available at the "
    "same time with no shifts or breaks; queues are first come, first served",
    "95% confidence intervals over the replications (t-distribution)",
]


def _ci(values: Sequence[float]) -> dict[str, float | None]:
    arr = np.asarray([v for v in values if v is not None and not np.isnan(v)], dtype=float)
    if arr.size == 0:
        return {"mean": None, "ci95_low": None, "ci95_high": None}
    mean = float(arr.mean())
    if arr.size < 2:
        return {"mean": r3(mean), "ci95_low": None, "ci95_high": None}
    half = float(stats.t.ppf(0.975, arr.size - 1) * arr.std(ddof=1) / np.sqrt(arr.size))
    return {"mean": r3(mean), "ci95_low": r3(mean - half), "ci95_high": r3(mean + half)}


def _template_indices(model: SimulationModel, replications: int, seed: int) -> list[np.ndarray]:
    n = model.n_cases
    return [np.random.default_rng([seed, r]).integers(0, n, size=n) for r in range(replications)]


def _rep_metrics(out: ReplicationOutput) -> dict[str, float]:
    cycle = out.cycle_hours
    days = out.horizon_hours / 24.0
    return {
        "median_cycle_hours": float(np.median(cycle)),
        "mean_cycle_hours": float(cycle.mean()),
        "p90_cycle_hours": float(np.quantile(cycle, 0.9)),
        "mean_queue_hours_per_case": float(out.queue_hours.mean()),
        "throughput_cases_per_day": float(len(cycle) / days) if days > 0 else float("nan"),
    }


def _kpi_metrics(
    model: SimulationModel, outputs: list[ReplicationOutput], kpis: Sequence[KpiDefinition]
) -> dict[str, list[float | None]]:
    """Configured time-based KPIs measured on the simulated logs, one value per replication."""
    origin = model.period[0]
    rows = []
    for r, out in enumerate(outputs):
        for j, activity, begin, finish in out.events:
            rows.append((f"r{r}-{j}", activity, begin, finish, f"r{r}"))
    frame = pd.DataFrame(rows, columns=[el.CASE_ID, el.ACTIVITY, "b", "f", "rep"])
    frame[el.TIMESTAMP] = origin + pd.to_timedelta(frame["b"], unit="h")
    frame[el.END_TIME] = origin + pd.to_timedelta(frame["f"], unit="h")
    frame[el.SOURCE_ROW] = range(len(frame))
    group = frame.drop_duplicates(el.CASE_ID).set_index(el.CASE_ID)["rep"]
    out: dict[str, list[float | None]] = {}
    for kpi in kpis:
        values = kpi_values_by_case_group(frame, kpi, group)
        out[f"kpi:{kpi.id}"] = [values.get(f"r{r}") for r in range(len(outputs))]
    return out


def _run(
    model: SimulationModel,
    compiled: CompiledScenario,
    indices: list[np.ndarray],
    kpis: Sequence[KpiDefinition],
) -> tuple[dict[str, list[float | None]], list[ReplicationOutput]]:
    outputs = [
        simulate_replication(compiled, model.arrival_offsets_hours, idx, record_events=bool(kpis))
        for idx in indices
    ]
    per_rep: dict[str, list[float | None]] = {}
    for out in outputs:
        for k, v in _rep_metrics(out).items():
            per_rep.setdefault(k, []).append(v)
    if kpis:
        per_rep.update(_kpi_metrics(model, outputs, kpis))
    return per_rep, outputs


def _pools(compiled: CompiledScenario, outputs: list[ReplicationOutput]) -> list[dict[str, Any]]:
    rows = []
    for key, cap in sorted(compiled.capacity.items()):
        util = [
            o.pool_busy_hours.get(key, 0.0) / (cap * o.horizon_hours) if o.horizon_hours else 0.0
            for o in outputs
        ]
        queue = [
            float(np.mean(o.pool_queue_hours[key])) for o in outputs if o.pool_queue_hours.get(key)
        ]
        rows.append(
            {
                "activity": key[0],
                "partition": key[1],
                "capacity": cap,
                "utilization": _ci(util),
                "mean_queue_hours": _ci(queue),
            }
        )
    return rows


def _wait_before(outputs: list[ReplicationOutput], top: int = 8) -> list[dict[str, Any]]:
    acts = sorted({a for o in outputs for a in o.wait_before})
    rows = []
    for a in acts:
        means = [float(np.mean(o.wait_before[a])) for o in outputs if o.wait_before.get(a)]
        rows.append({"activity": a, "mean_wait_hours": _ci(means)})
    rows.sort(key=lambda r: -(r["mean_wait_hours"]["mean"] or 0))
    return rows[:top]


def _diff(base: list[float | None], alt: list[float | None]) -> dict[str, Any]:
    pairs = [(b, a) for b, a in zip(base, alt, strict=True) if b is not None and a is not None]
    if not pairs:
        return {"diff": None}
    d = _ci([a - b for b, a in pairs])
    base_mean = float(np.mean([b for b, _ in pairs]))
    lo, hi = d["ci95_low"], d["ci95_high"]
    return {
        "diff": d["mean"],
        "diff_ci95_low": lo,
        "diff_ci95_high": hi,
        "pct_change": r3(100.0 * d["mean"] / base_mean)
        if base_mean and d["mean"] is not None
        else None,
        "significant": bool(lo is not None and hi is not None and (lo > 0 or hi < 0)),
    }


def _validation(model: SimulationModel, median_mean: float | None, tolerance: float) -> dict:
    actual = float(model.actual_cycle_hours.median())
    err = abs(median_mean - actual) / actual * 100.0 if median_mean is not None and actual else None
    return {
        "actual_median_cycle_hours": r3(actual),
        "simulated_median_cycle_hours": r3(median_mean) if median_mean is not None else None,
        "error_pct": r3(err) if err is not None else None,
        "tolerance_pct": tolerance,
        "within_tolerance": bool(err is not None and err <= tolerance),
    }


def _evidence(model: SimulationModel, scenarios: Sequence[Scenario]) -> list[str]:
    """Observed cases that a scenario's activity/segment changes touch."""
    picked: list[str] = []
    for sc in scenarios:
        for ch in sc.changes:
            if not ch.activity:
                continue
            for t in model.templates:
                touched = any(s.activity == ch.activity for s in t.steps) and all(
                    t.attributes.get(k) == v for k, v in ch.segment.items()
                )
                if touched and t.case_id not in picked:
                    picked.append(t.case_id)
                if len(picked) >= MAX_EVIDENCE_CASES:
                    return picked
    return picked


def _common_warnings(model: SimulationModel) -> list[str]:
    w = list(model.warnings)
    if model.n_cases < 30:
        w.append(f"only {model.n_cases} cases to learn from; estimates are rough")
    return w


def compare_scenarios(
    model: SimulationModel,
    scenarios: Sequence[Scenario],
    *,
    replications: int = DEFAULT_REPLICATIONS,
    seed: int = DEFAULT_SEED,
    kpis: Sequence[KpiDefinition] = (),
    tolerance_pct: float = DEFAULT_TOLERANCE_PCT,
) -> AnalysisResult:
    """Simulate the baseline and each scenario; report metrics with 95% CI and the
    difference from the baseline. Raises ValueError for an invalid scenario."""
    if replications < 2:
        raise ValueError("need at least 2 replications")
    compiled = [compile_scenario(model, s) for s in scenarios]
    kpis = [k for k in kpis if k.type in TIME_BASED_KPI_TYPES]
    indices = _template_indices(model, replications, seed)
    base_c = compile_scenario(model, Scenario(name=BASELINE))
    base_rep, base_out = _run(model, base_c, indices, kpis)
    base_metrics = {k: _ci(v) for k, v in base_rep.items()}
    base_pools = _pools(base_c, base_out)

    rows = [
        {
            "name": BASELINE,
            "changes": [],
            "metrics": base_metrics,
            "resource_pools": base_pools,
            "wait_before_activity": _wait_before(base_out),
        }
    ]
    for sc, comp in zip(scenarios, compiled, strict=True):
        rep, outs = _run(model, comp, indices, kpis)
        rows.append(
            {
                "name": sc.name,
                "changes": [c.describe() for c in sc.changes],
                "metrics": {k: _ci(v) for k, v in rep.items()},
                "vs_baseline": {k: _diff(base_rep[k], rep[k]) for k in rep},
                "resource_pools": _pools(comp, outs),
                "wait_before_activity": _wait_before(outs),
            }
        )

    validation = _validation(model, base_metrics["median_cycle_hours"]["mean"], tolerance_pct)
    warnings = _common_warnings(model)
    if not validation["within_tolerance"]:
        warnings.append(
            f"baseline median cycle time is off by {validation['error_pct']}% from the data "
            f"(tolerance {tolerance_pct}%); treat scenario results with extra care"
        )
    max_util = max((p["utilization"]["mean"] or 0.0 for p in base_pools), default=0.0)
    if base_pools and max_util < LOW_UTILIZATION:
        warnings.append(
            f"modelled resources are idle most of the time (highest utilization "
            f"{r3(max_util * 100)}%); observed waits are not explained by resource queues, so "
            "capacity changes barely move the results"
        )
    assumptions = [*BASE_ASSUMPTIONS, f"{replications} replications, random seed {seed}"]
    if kpis:
        assumptions.append(
            "KPIs are measured on the simulated logs with the configured definitions"
        )
    return AnalysisResult(
        value={
            "replications": replications,
            "seed": seed,
            "simulated_cases_per_replication": model.n_cases,
            "is_estimate": True,
            "baseline_validation": validation,
            "kpis": [{"id": k.id, "name": k.name, "unit": k.unit} for k in kpis],
            "scenarios": rows,
        },
        method="trace-driven discrete-event simulation (SimPy), baseline vs scenarios with "
        "common random numbers",
        n_cases=model.n_cases,
        period=(model.period[0].to_pydatetime(), model.period[1].to_pydatetime()),
        filters={"scenarios": [s.model_dump() for s in scenarios]},
        assumptions=assumptions,
        warnings=warnings,
        evidence_case_ids=_evidence(model, scenarios),
    )


def sensitivity_analysis(
    model: SimulationModel,
    *,
    delta: float = 0.2,
    replications: int = DEFAULT_REPLICATIONS,
    seed: int = DEFAULT_SEED,
    top_waits: int = 5,
    metric: str = "median_cycle_hours",
) -> AnalysisResult:
    """How much ``metric`` moves when each parameter is set to -delta and +delta.

    Parameters: arrival rate, service time of each activity with a resource
    pool, and the waits before the ``top_waits`` activities with the most
    total waiting. Rows are sorted by swing (largest first).
    """
    if not 0 < delta < 1:
        raise ValueError("delta must be between 0 and 1")
    indices = _template_indices(model, replications, seed)
    base_rep, _ = _run(model, compile_scenario(model, Scenario(name=BASELINE)), indices, ())
    if metric not in base_rep:
        raise ValueError(f"unknown metric {metric!r}; known: {', '.join(base_rep)}")
    base = _ci(base_rep[metric])

    total_delay: dict[str, float] = {}
    for t in model.templates:
        for s in t.steps:
            total_delay[s.activity] = total_delay.get(s.activity, 0.0) + s.delay_hours
    waits = [a for a, v in sorted(total_delay.items(), key=lambda kv: -kv[1]) if v > 0][:top_waits]

    params: list[tuple[str, dict[str, Any]]] = [("arrival rate", {"type": "arrival_rate"})]
    params += [
        (f"service time: {a}", {"type": "service_time", "activity": a})
        for a in sorted(model.pool_partition_by)
    ]
    params += [(f"wait before: {a}", {"type": "waiting_time", "activity": a}) for a in waits]

    rows = []
    for label, change in params:
        values = {}
        for side, f in (("low", 1 - delta), ("high", 1 + delta)):
            sc = Scenario(name=f"{label} x{f:g}", changes=[{**change, "factor": f}])
            rep, _ = _run(model, compile_scenario(model, sc), indices, ())
            values[side] = _ci(rep[metric])["mean"]
        lo, hi = values["low"], values["high"]
        swing = abs(hi - lo) if lo is not None and hi is not None else None
        rows.append(
            {
                "parameter": label,
                "change": change,
                f"{metric}_at_minus": lo,
                f"{metric}_at_plus": hi,
                "swing": r3(swing) if swing is not None else None,
                "swing_pct_of_baseline": (
                    r3(100.0 * swing / base["mean"]) if swing is not None and base["mean"] else None
                ),
            }
        )
    rows.sort(key=lambda r: -(r["swing"] or 0))
    return AnalysisResult(
        value={
            "metric": metric,
            "delta_pct": r3(delta * 100),
            "baseline": base,
            "replications": replications,
            "seed": seed,
            "is_estimate": True,
            "parameters": rows,
        },
        method=f"one-at-a-time sensitivity: each parameter x(1-{delta:g}) and x(1+{delta:g}), "
        "trace-driven SimPy simulation with common random numbers",
        n_cases=model.n_cases,
        period=(model.period[0].to_pydatetime(), model.period[1].to_pydatetime()),
        filters={"delta": delta, "metric": metric},
        assumptions=[*BASE_ASSUMPTIONS, "parameters are changed one at a time (no interactions)"],
        warnings=_common_warnings(model),
        evidence_case_ids=[],
    )
