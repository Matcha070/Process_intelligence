"""Request/response models for the HTTP API."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class OrganizationOut(BaseModel):
    id: uuid.UUID
    name: str


class TemplateOut(BaseModel):
    id: str
    domain: str
    process_name: str
    description: str


class ProcessCreate(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    template_id: str | None = None
    configuration: dict[str, Any] | None = None

    @model_validator(mode="after")
    def one_source(self) -> ProcessCreate:
        if (self.template_id is None) == (self.configuration is None):
            raise ValueError("give exactly one of template_id or configuration")
        return self


class ActivityOut(BaseModel):
    name: str
    label: str | None = None
    aliases: list[str] = Field(default_factory=list)


class ProcessOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    domain: str | None = None
    config_version: int
    created_at: datetime
    field_mapping: dict[str, Any] | None = None
    case_attributes: list[str] = Field(default_factory=list)
    activities: list[ActivityOut] = Field(default_factory=list)
    event_count: int | None = None
    case_count: int | None = None


class ImportJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    process_id: uuid.UUID
    source_filename: str | None
    status: str
    configuration: dict[str, Any]
    data_quality_summary: dict[str, Any] | None
    error_message: str | None
    rows_total: int | None
    rows_imported: int | None
    created_at: datetime
    finished_at: datetime | None
