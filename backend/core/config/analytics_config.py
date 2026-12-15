"""Typed KPI, business-rule and reference-model sections of a domain config.

Only generic *types* live here (see docs/DomainConfig.md sections 2-3); which
activities they point at comes from the YAML, never from code (rule R1).
"""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Aggregate = Literal["median", "mean", "p90", "sum", "min", "max"]
Direction = Literal["higher_is_better", "lower_is_better"]
Severity = Literal["low", "medium", "high"]

_DURATION = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(s|m|min|h|d|w)\s*$")
_SECONDS = {"s": 1, "m": 60, "min": 60, "h": 3600, "d": 86400, "w": 604800}


def parse_duration(value: str | int | float) -> timedelta:
    """``"72h"``, ``"30m"``, ``"5d"`` or a number of hours."""
    if isinstance(value, int | float):
        return timedelta(hours=float(value))
    match = _DURATION.match(value)
    if not match:
        raise ValueError(f"bad duration {value!r}: use a number with s, m, h, d or w")
    return timedelta(seconds=float(match.group(1)) * _SECONDS[match.group(2)])


class _Base(BaseModel):
    # ``from`` is a Python keyword, so the field is ``from_`` with alias ``from``.
    model_config = ConfigDict(extra="forbid", populate_by_name=True, serialize_by_alias=True)


class _KpiBase(_Base):
    id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9_\-]+$")
    name: str = Field(min_length=1)
    unit: str | None = None
    target: float | None = None
    warning_threshold: float | None = None
    direction: Direction | None = None
    include_incomplete: bool = False
    description: str | None = None


class DurationBetweenKpi(_KpiBase):
    type: Literal["duration_between"]
    from_: str = Field(alias="from", min_length=1)
    to: str = Field(min_length=1)
    aggregate: Aggregate = "median"


class ActivityDurationKpi(_KpiBase):
    type: Literal["activity_duration"]
    activity: str = Field(min_length=1)
    aggregate: Aggregate = "median"


class WaitingBeforeKpi(_KpiBase):
    type: Literal["waiting_before"]
    activity: str = Field(min_length=1)
    aggregate: Aggregate = "median"


class CaseRateWithActivityKpi(_KpiBase):
    type: Literal["case_rate_with_activity"]
    activity: str | list[str]

    def activity_list(self) -> list[str]:
        return [self.activity] if isinstance(self.activity, str) else list(self.activity)


class ReworkRateKpi(_KpiBase):
    type: Literal["rework_rate"]
    activities: list[str] | None = None


class SlaComplianceKpi(_KpiBase):
    type: Literal["sla_compliance"]
    from_: str = Field(alias="from", min_length=1)
    to: str = Field(min_length=1)
    max_duration: str

    @field_validator("max_duration", mode="before")
    @classmethod
    def check_duration(cls, value: str | int | float) -> str:
        parse_duration(value)
        return str(value) if isinstance(value, str) else f"{value}h"


class ThroughputKpi(_KpiBase):
    type: Literal["throughput"]
    end_activity: str | list[str]
    per: Literal["day", "week"] = "day"

    def activity_list(self) -> list[str]:
        if isinstance(self.end_activity, str):
            return [self.end_activity]
        return list(self.end_activity)


class AttributeSumPerCaseKpi(_KpiBase):
    type: Literal["attribute_sum_per_case"]
    attribute: str = Field(min_length=1)
    aggregate: Aggregate = "mean"


KpiDefinition = Annotated[
    DurationBetweenKpi
    | ActivityDurationKpi
    | WaitingBeforeKpi
    | CaseRateWithActivityKpi
    | ReworkRateKpi
    | SlaComplianceKpi
    | ThroughputKpi
    | AttributeSumPerCaseKpi,
    Field(discriminator="type"),
]


class _RuleBase(_Base):
    id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9_\-]+$")
    name: str = Field(min_length=1)
    severity: Severity = "medium"
    description: str | None = None


class MustPrecedeRule(_RuleBase):
    type: Literal["must_precede"]
    first: str = Field(min_length=1)
    then: str = Field(min_length=1)


class MustNotCooccurRule(_RuleBase):
    type: Literal["must_not_cooccur"]
    activities: list[str] = Field(min_length=2)


class MaxOccurrencesRule(_RuleBase):
    type: Literal["max_occurrences"]
    activity: str = Field(min_length=1)
    max: int = Field(ge=0)


class SegregationOfDutiesRule(_RuleBase):
    type: Literal["segregation_of_duties"]
    activities: list[str] = Field(min_length=2)


class MaxDurationRule(_RuleBase):
    type: Literal["max_duration"]
    from_: str = Field(alias="from", min_length=1)
    to: str = Field(min_length=1)
    max_duration: str

    @field_validator("max_duration", mode="before")
    @classmethod
    def check_duration(cls, value: str | int | float) -> str:
        parse_duration(value)
        return str(value) if isinstance(value, str) else f"{value}h"


BusinessRule = Annotated[
    MustPrecedeRule
    | MustNotCooccurRule
    | MaxOccurrencesRule
    | SegregationOfDutiesRule
    | MaxDurationRule,
    Field(discriminator="type"),
]


class ReferenceModel(_Base):
    """ADR-008: the first reference model is an ordered happy path."""

    type: Literal["sequence"] = "sequence"
    happy_path: list[str] = Field(min_length=2)

    @model_validator(mode="after")
    def unique_steps(self) -> ReferenceModel:
        if len(set(self.happy_path)) != len(self.happy_path):
            raise ValueError("happy_path steps must be unique")
        return self


def referenced_activities(item: BaseModel) -> list[str]:
    """Activity names a KPI, rule or reference model points at (for validation)."""
    names: list[str] = []
    for field in ("from_", "to", "activity", "first", "then", "end_activity"):
        value = getattr(item, field, None)
        if isinstance(value, str):
            names.append(value)
        elif isinstance(value, list):
            names.extend(value)
    for field in ("activities", "happy_path"):
        value = getattr(item, field, None)
        if value:
            names.extend(value)
    return names
