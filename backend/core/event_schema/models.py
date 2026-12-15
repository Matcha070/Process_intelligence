"""Universal event schema shared by every domain.

Nothing here may refer to a specific domain (rule R1 in CLAUDE.md).
"""

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Event(BaseModel):
    """One normalized event in a case.

    Timestamps must carry a timezone and are converted to UTC (rule R8).
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    case_id: str = Field(min_length=1)
    activity: str = Field(min_length=1)
    timestamp: datetime
    event_id: str | None = None
    organization_id: str | None = None
    process_id: str | None = None
    event_end_time: datetime | None = None
    lifecycle: Literal["start", "complete"] | None = None
    resource_id: str | None = None
    resource_type: Literal["person", "team", "machine", "system"] | None = None
    department: str | None = None
    status: str | None = None
    channel: str | None = None
    priority: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)

    @field_validator("timestamp", "event_end_time")
    @classmethod
    def require_timezone_and_convert_to_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a timezone")
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def check_end_not_before_start(self) -> "Event":
        if self.event_end_time is not None and self.event_end_time < self.timestamp:
            raise ValueError("event_end_time must not be before timestamp")
        return self
