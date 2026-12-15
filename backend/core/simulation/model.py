"""Baseline simulation model learned from an event log, and what-if scenarios.

The model is *trace driven* (ADR-017): it keeps every observed case as a
template (its activity sequence, the wait before each step and each step's
service time) and the observed arrival times. Nothing here knows a domain
(rule R1): activities, resource pools and segments come from the data and the
process config.

Wait vs queue: the wait observed before a step is kept as a delay that is not
caused by the modelled resources (hand-offs, batching, working hours). On top
of it, a step whose activity has a resource pool queues for a free resource.
Capacity changes therefore only act on that queue.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator

from core import event_log as el
from core.analytics.timing import case_table
from core.process_discovery._common import hours, ordered

ALL = "*"  # partition key of an activity whose pool is not split


@dataclass(frozen=True)
class Step:
    activity: str
    delay_hours: float
    service_hours: float
    pool: tuple[str, str] | None  # (activity, partition value) or None = no queue


@dataclass(frozen=True)
class CaseTemplate:
    case_id: str
    steps: tuple[Step, ...]
    attributes: Mapping[str, str]


@dataclass
class SimulationModel:
    templates: list[CaseTemplate]
    arrival_offsets_hours: np.ndarray  # sorted, first = 0
    pool_capacity: dict[tuple[str, str], int]
    pool_partition_by: dict[str, str | None]  # activity -> attribute (None = one pool)
    actual_cycle_hours: pd.Series
    period: tuple[pd.Timestamp, pd.Timestamp]
    has_end_times: bool
    warnings: list[str] = field(default_factory=list)

    @property
    def n_cases(self) -> int:
        return len(self.templates)

    @property
    def activities(self) -> set[str]:
        return {s.activity for t in self.templates for s in t.steps}

    def pools_of(self, activity: str) -> list[tuple[str, str]]:
        return sorted(k for k in self.pool_capacity if k[0] == activity)


def build_simulation_model(
    events: pd.DataFrame,
    case_attributes: pd.DataFrame | None = None,
    pool_partition_by: Mapping[str, str | None] | None = None,
) -> SimulationModel:
    """Learn a baseline model from a standard event log.

    A resource pool is made for each activity that has both a service time
    (end - start > 0) and resource ids; its capacity is the number of distinct
    resources seen doing it (per partition when ``pool_partition_by`` names a
    case attribute for that activity).
    """
    df = ordered(events)
    if df.empty:
        raise ValueError("event log is empty")
    df[el.CASE_ID] = df[el.CASE_ID].astype(str)
    warnings: list[str] = []
    has_end = bool(df[el.END_TIME].notna().any())
    if not has_end:
        warnings.append(
            "no end timestamps: service times are 0 and no resource queues are modelled"
        )

    end = df[el.END_TIME].fillna(df[el.TIMESTAMP])
    df["_service"] = hours(end - df[el.TIMESTAMP]).clip(lower=0).fillna(0.0)
    prev_end = end.groupby(df[el.CASE_ID]).shift(1)
    df["_delay"] = hours(df[el.TIMESTAMP] - prev_end).clip(lower=0).fillna(0.0)

    attrs = pd.DataFrame(index=pd.Index(df[el.CASE_ID].unique()))
    if case_attributes is not None and not case_attributes.empty:
        ca = case_attributes.copy()
        ca.index = ca.index.astype(str)
        attrs = ca.reindex(attrs.index)

    partition = dict(pool_partition_by or {})
    resource = df[el.RESOURCE] if el.RESOURCE in df.columns else pd.Series(None, index=df.index)
    pooled: dict[str, str | None] = {}
    for activity, rows in df.groupby(el.ACTIVITY, sort=True):
        if (rows["_service"] > 0).any() and resource.loc[rows.index].notna().any():
            part = partition.get(str(activity))
            if part and part not in attrs.columns:
                warnings.append(f"pool partition '{part}' for {activity} not in case attributes")
                part = None
            pooled[str(activity)] = part
    if not pooled and has_end:
        warnings.append("no resource ids with service times: no resource queues are modelled")

    def pool_key(activity: str, case_id: str) -> tuple[str, str] | None:
        if activity not in pooled:
            return None
        part = pooled[activity]
        if part is None:
            return (activity, ALL)
        value = attrs.at[case_id, part]
        return (activity, ALL if pd.isna(value) else str(value))

    df["_pool"] = [
        pool_key(a, c) for a, c in zip(df[el.ACTIVITY].astype(str), df[el.CASE_ID], strict=True)
    ]
    capacity: dict[tuple[str, str], int] = {}
    for key, rows in df[df["_pool"].notna()].groupby("_pool", sort=True):
        capacity[key] = max(1, int(resource.loc[rows.index].nunique()))

    attr_text = attrs.astype("string")
    templates = []
    for case_id, rows in df.groupby(el.CASE_ID, sort=False):
        steps = tuple(
            Step(str(a), float(d), float(s), p)
            for a, d, s, p in zip(
                rows[el.ACTIVITY], rows["_delay"], rows["_service"], rows["_pool"], strict=True
            )
        )
        row = attr_text.loc[case_id] if len(attr_text.columns) else {}
        templates.append(
            CaseTemplate(
                str(case_id),
                steps,
                {k: str(v) for k, v in dict(row).items() if not pd.isna(v)},
            )
        )

    starts = df.groupby(el.CASE_ID, sort=False)[el.TIMESTAMP].min().sort_values()
    offsets = hours(starts - starts.iloc[0]).to_numpy(dtype=float)
    cases = case_table(df)
    return SimulationModel(
        templates=templates,
        arrival_offsets_hours=offsets,
        pool_capacity=capacity,
        pool_partition_by=pooled,
        actual_cycle_hours=cases["cycle_hours"],
        period=(starts.iloc[0], end.max()),
        has_end_times=has_end,
        warnings=warnings,
    )


# --- scenarios ---------------------------------------------------------------

ChangeType = Literal["capacity", "service_time", "waiting_time", "arrival_rate"]


class ScenarioChange(BaseModel):
    """One what-if change.

    * capacity: ``capacity_delta`` resources for ``activity`` (optionally one
      partition, via ``segment`` = {partition attribute: value})
    * service_time / waiting_time: multiply by ``factor`` for ``activity``
      (all activities if omitted), optionally only for cases in ``segment``
    * arrival_rate: multiply the arrival rate by ``factor``
    """

    model_config = ConfigDict(extra="forbid")

    type: ChangeType
    activity: str | None = None
    segment: dict[str, str] = Field(default_factory=dict)
    capacity_delta: int | None = Field(None, ge=-50, le=50)
    factor: float | None = Field(None, gt=0, le=10)

    @model_validator(mode="after")
    def check_fields(self) -> ScenarioChange:
        if self.type == "capacity":
            if not self.activity or not self.capacity_delta:
                raise ValueError("capacity change needs activity and a non-zero capacity_delta")
            if self.factor is not None:
                raise ValueError("capacity change takes capacity_delta, not factor")
        else:
            if self.factor is None:
                raise ValueError(f"{self.type} change needs factor")
            if self.capacity_delta is not None:
                raise ValueError(f"{self.type} change takes factor, not capacity_delta")
        if self.type == "arrival_rate" and (self.activity or self.segment):
            raise ValueError("arrival_rate change applies to all cases (no activity or segment)")
        return self

    def describe(self) -> str:
        where = f" for {self.activity}" if self.activity else ""
        seg = ", ".join(f"{k}={v}" for k, v in self.segment.items())
        where += f" [{seg}]" if seg else ""
        if self.type == "capacity":
            return f"capacity {self.capacity_delta:+d}{where}"
        return f"{self.type} x{self.factor:g}{where}"


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    changes: list[ScenarioChange] = Field(default_factory=list, max_length=20)


@dataclass(frozen=True)
class CompiledScenario:
    name: str
    capacity: dict[tuple[str, str], int]
    arrival_factor: float
    steps: list[list[tuple[float, float, tuple[str, str] | None]]]  # per template
    activities: list[list[str]]


def compile_scenario(model: SimulationModel, scenario: Scenario) -> CompiledScenario:
    """Check a scenario against the model and pre-compute scaled step times."""
    capacity = dict(model.pool_capacity)
    arrival = 1.0
    service: list[ScenarioChange] = []
    waiting: list[ScenarioChange] = []
    known_activities = model.activities
    for ch in scenario.changes:
        if ch.activity and ch.activity not in known_activities:
            raise ValueError(
                f"unknown activity {ch.activity!r}; known: {', '.join(sorted(known_activities))}"
            )
        if ch.type == "arrival_rate":
            arrival *= ch.factor or 1.0
        elif ch.type == "service_time":
            service.append(ch)
        elif ch.type == "waiting_time":
            waiting.append(ch)
        else:
            _apply_capacity(model, capacity, ch)
        if ch.type in ("service_time", "waiting_time"):
            _check_segment(model, ch.segment)

    def factor(changes: list[ScenarioChange], activity: str, attrs: Mapping[str, str]) -> float:
        f = 1.0
        for ch in changes:
            if ch.activity not in (None, activity):
                continue
            if all(attrs.get(k) == v for k, v in ch.segment.items()):
                f *= ch.factor or 1.0
        return f

    steps = []
    activities = []
    for t in model.templates:
        steps.append(
            [
                (
                    s.delay_hours * factor(waiting, s.activity, t.attributes),
                    s.service_hours * factor(service, s.activity, t.attributes),
                    s.pool,
                )
                for s in t.steps
            ]
        )
        activities.append([s.activity for s in t.steps])
    return CompiledScenario(scenario.name, capacity, arrival, steps, activities)


def _check_segment(model: SimulationModel, segment: Mapping[str, str]) -> None:
    for name, value in segment.items():
        values = {t.attributes.get(name) for t in model.templates} - {None}
        if not values:
            raise ValueError(f"unknown case attribute {name!r}")
        if value not in values:
            raise ValueError(f"no case has {name}={value!r}; values: {', '.join(sorted(values))}")


def _apply_capacity(
    model: SimulationModel, capacity: dict[tuple[str, str], int], ch: ScenarioChange
) -> None:
    activity = ch.activity or ""
    pools = model.pools_of(activity)
    if not pools:
        pooled = ", ".join(sorted(model.pool_partition_by)) or "none"
        raise ValueError(
            f"{activity!r} has no resource pool (needs resource ids and service times); "
            f"activities with pools: {pooled}"
        )
    part = model.pool_partition_by.get(activity)
    if ch.segment:
        if part is None or set(ch.segment) != {part}:
            expected = f"{{'{part}': ...}}" if part else "no segment"
            raise ValueError(f"capacity of {activity!r} is set per {expected}")
        pools = [k for k in pools if k[1] == ch.segment[part]]
        if not pools:
            raise ValueError(f"no {activity!r} pool for {part}={ch.segment[part]!r}")
    for key in pools:
        new = capacity[key] + (ch.capacity_delta or 0)
        if new < 1:
            raise ValueError(f"capacity of {key[0]} [{key[1]}] would drop below 1")
        capacity[key] = new
