"""SQLAlchemy models for the core tables (see docs/DataModel.md, section 3).

Only the first group of tables lives here for now: organizations, processes,
activities, cases and events. Every time column is ``timestamptz`` (rule R8).
``domain_id`` and ``events.resource_id`` have no foreign key yet because the
``domains`` and ``resources`` tables come in a later migration.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )


def _created_at() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


def _org_fk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )


def _process_fk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True),
        ForeignKey("processes.id", ondelete="CASCADE"),
        nullable=False,
    )


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = _created_at()


class Process(Base):
    __tablename__ = "processes"

    id: Mapped[uuid.UUID] = _uuid_pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    domain_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default="active")
    # Snapshot of the validated domain config (core.config.DomainConfig) used for imports.
    configuration: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    config_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_processes_organization_id_name"),
    )


class Activity(Base):
    __tablename__ = "activities"

    id: Mapped[uuid.UUID] = _uuid_pk()
    process_id: Mapped[uuid.UUID] = _process_fk()
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint(
            "process_id",
            "normalized_name",
            name="uq_activities_process_id_normalized_name",
        ),
    )


class Case(Base):
    __tablename__ = "cases"

    id: Mapped[uuid.UUID] = _uuid_pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    process_id: Mapped[uuid.UUID] = _process_fk()
    external_case_id: Mapped[str] = mapped_column(String(255), nullable=False)
    attributes: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "process_id",
            "external_case_id",
            name="uq_cases_org_process_external_case_id",
        ),
    )


class Event(Base):
    __tablename__ = "events"

    id: Mapped[uuid.UUID] = _uuid_pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    process_id: Mapped[uuid.UUID] = _process_fk()
    case_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False
    )
    activity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("activities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    event_end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lifecycle: Mapped[str | None] = mapped_column(String(16))
    resource_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    attributes: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    source_record_id: Mapped[str | None] = mapped_column(String(255))
    # Which upload produced this event (lineage); NULL for rows loaded by scripts.
    import_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("import_jobs.id", ondelete="SET NULL")
    )

    __table_args__ = (
        CheckConstraint(
            "event_end_time IS NULL OR event_end_time >= timestamp",
            name="end_not_before_start",
        ),
        CheckConstraint(
            "lifecycle IS NULL OR lifecycle IN ('start', 'complete')",
            name="lifecycle_valid",
        ),
        Index(
            "ix_events_org_process_case_timestamp",
            "organization_id",
            "process_id",
            "case_id",
            "timestamp",
        ),
        Index("ix_events_activity_id", "activity_id"),
    )


class ActivityMapping(Base):
    """Raw source activity name -> normalized activity, per process."""

    __tablename__ = "activity_mappings"

    id: Mapped[uuid.UUID] = _uuid_pk()
    process_id: Mapped[uuid.UUID] = _process_fk()
    source_activity_name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_activity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("activities.id", ondelete="CASCADE"), nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "process_id",
            "source_activity_name",
            name="uq_activity_mappings_process_id_source_activity_name",
        ),
    )


class ImportJob(Base):
    """One file upload: its mapping, outcome and data quality summary."""

    __tablename__ = "import_jobs"

    id: Mapped[uuid.UUID] = _uuid_pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    process_id: Mapped[uuid.UUID] = _process_fk()
    source_filename: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default="pending")
    # field mapping and activity overrides used for this import
    configuration: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    data_quality_summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error_message: Mapped[str | None] = mapped_column(Text)
    rows_total: Mapped[int | None] = mapped_column(Integer)
    rows_imported: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = _created_at()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("status IN ('pending', 'completed', 'failed')", name="status_valid"),
        Index("ix_import_jobs_org_process_created", "organization_id", "process_id", "created_at"),
    )


class AgentRun(Base):
    """One question to the AI agent: input, tool trace, answer (docs/AgentDesign.md 8).

    ``tool_trace`` is JSONB like ``attributes``/``configuration``: a list of
    {tool, args, method, n_cases, warnings, duration_ms, error} whose shape
    follows the tool catalog (ADR-014).
    """

    __tablename__ = "agent_runs"

    id: Mapped[uuid.UUID] = _uuid_pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    process_id: Mapped[uuid.UUID] = _process_fk()
    user_id: Mapped[str | None] = mapped_column(String(255))
    input: Mapped[str] = mapped_column(Text, nullable=False)
    output: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    tool_trace: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    model: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        CheckConstraint(
            "status IN ('success', 'abstained', 'refused', 'error')", name="status_valid"
        ),
        Index("ix_agent_runs_org_process_created", "organization_id", "process_id", "created_at"),
    )


class LlmCredential(Base):
    """An organization's own LLM API key (ADR-016), encrypted with the server key.

    The plain key is never stored or returned; ``key_hint`` keeps the last 4
    characters for display. The endpoint (base URL) is server config only.
    """

    __tablename__ = "llm_credentials"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False, server_default="typhoon")
    encrypted_api_key: Mapped[str] = mapped_column(Text, nullable=False)
    key_hint: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str | None] = mapped_column(String(128))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class SimulationScenario(Base):
    """A what-if scenario (docs/DataModel.md, ADR-017).

    ``parameters`` is JSONB like ``configuration``: the scenario's list of
    changes, validated by ``core.simulation.ScenarioChange``.
    """

    __tablename__ = "simulation_scenarios"

    id: Mapped[uuid.UUID] = _uuid_pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    process_id: Mapped[uuid.UUID] = _process_fk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_by: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (
        Index("ix_simulation_scenarios_org_process_created", "organization_id", "process_id",
              "created_at"),
    )  # fmt: skip


class SimulationResult(Base):
    """One run of a scenario against the baseline. ``result_data`` holds the full
    ``AnalysisResult`` (metrics with CI, assumptions, warnings)."""

    __tablename__ = "simulation_results"

    id: Mapped[uuid.UUID] = _uuid_pk()
    organization_id: Mapped[uuid.UUID] = _org_fk()
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("simulation_scenarios.id", ondelete="CASCADE"),
        nullable=False,
    )
    replications: Mapped[int] = mapped_column(Integer, nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    baseline_error_pct: Mapped[float | None] = mapped_column(Float)
    within_tolerance: Mapped[bool] = mapped_column(Boolean, nullable=False)
    result_data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = _created_at()

    __table_args__ = (Index("ix_simulation_results_scenario", "scenario_id"),)


# Tables that carry organization_id and get row-level security (tenant isolation).
TENANT_TABLES = (
    "processes",
    "cases",
    "events",
    "import_jobs",
    "agent_runs",
    "llm_credentials",
    "simulation_scenarios",
    "simulation_results",
)
