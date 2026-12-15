"""Pydantic schema for a domain config YAML (see docs/DomainConfig.md).

The schema is generic: it knows the *shape* of a config, never the content of a
specific domain (rule R1). KPIs, business rules and the reference model are
typed (core.config.analytics_config) and must refer to declared activities.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from core.config.analytics_config import (
    BusinessRule,
    KpiDefinition,
    ReferenceModel,
    referenced_activities,
)


class ProcessInfo(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str = Field(min_length=1)
    description: str | None = None
    case_label: str | None = None
    source_timezone: str = "UTC"

    @field_validator("source_timezone")
    @classmethod
    def check_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown timezone {value!r}") from exc
        return value


class FieldMappingConfig(BaseModel):
    """Which source column holds each standard field."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    activity: str = Field(min_length=1)
    timestamp: str = Field(min_length=1)
    event_end_time: str | None = None
    resource_id: str | None = None
    source_record_id: str | None = None


class ActivityDefinition(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)
    label_th: str | None = None

    @field_validator("aliases", mode="before")
    @classmethod
    def none_to_empty(cls, value: Any) -> Any:
        return [] if value is None else value


class CaseAttribute(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str = Field(min_length=1)
    type: str = "category"


class ResourcePoolConfig(BaseModel):
    """Simulation: the resources of ``activity`` form separate pools per value of
    the case attribute ``partition_by`` (e.g. one pool per site)."""

    model_config = ConfigDict(extra="forbid")

    activity: str = Field(min_length=1)
    partition_by: str | None = None


class SimulationSettings(BaseModel):
    """Optional ``simulation`` section (Phase 5, ADR-017)."""

    model_config = ConfigDict(extra="forbid")

    resource_pools: list[ResourcePoolConfig] = Field(default_factory=list)
    replications: int = Field(30, ge=5, le=200)
    baseline_tolerance_pct: float = Field(10.0, gt=0, le=100)


class DomainConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    domain: str = Field(min_length=1)
    process: ProcessInfo
    field_mapping: FieldMappingConfig
    activities: list[ActivityDefinition] = Field(min_length=1)
    start_activities: list[str] = Field(default_factory=list)
    end_activities: list[str] = Field(default_factory=list)
    case_attributes: list[CaseAttribute] = Field(default_factory=list)
    kpis: list[KpiDefinition] = Field(default_factory=list)
    business_rules: list[BusinessRule] = Field(default_factory=list)
    reference_model: ReferenceModel | None = None
    glossary: dict[str, str] = Field(default_factory=dict)
    simulation: SimulationSettings | None = None

    @model_validator(mode="after")
    def check_activity_references(self) -> DomainConfig:
        names = [a.name for a in self.activities]
        if len(set(names)) != len(names):
            raise ValueError("activity names must be unique")
        known = set(names)
        for field in ("start_activities", "end_activities"):
            unknown = [a for a in getattr(self, field) if a not in known]
            if unknown:
                raise ValueError(f"{field} refers to unknown activities: {unknown}")
        sections = {"kpis": self.kpis, "business_rules": self.business_rules}
        for section, items in sections.items():
            ids = [item.id for item in items]
            if len(set(ids)) != len(ids):
                raise ValueError(f"{section} ids must be unique")
            for item in items:
                unknown = [a for a in referenced_activities(item) if a not in known]
                if unknown:
                    raise ValueError(f"{section}.{item.id} refers to unknown activities: {unknown}")
        if self.reference_model:
            unknown = [a for a in self.reference_model.happy_path if a not in known]
            if unknown:
                raise ValueError(f"reference_model refers to unknown activities: {unknown}")
        if self.simulation:
            attrs = {a.name for a in self.case_attributes}
            for pool in self.simulation.resource_pools:
                if pool.activity not in known:
                    raise ValueError(
                        f"simulation pool refers to unknown activity {pool.activity!r}"
                    )
                if pool.partition_by and attrs and pool.partition_by not in attrs:
                    raise ValueError(
                        f"simulation pool partition_by {pool.partition_by!r} "
                        "is not a case attribute"
                    )
        return self

    def alias_map(self) -> dict[str, str]:
        """Raw name -> normalized name, including each name mapped to itself."""
        mapping: dict[str, str] = {}
        for activity in self.activities:
            mapping[activity.name] = activity.name
            for alias in activity.aliases:
                mapping[alias] = activity.name
        return mapping


def load_domain_config(path: str | Path) -> DomainConfig:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    return DomainConfig.model_validate(data)
