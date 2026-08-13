from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EventType(StrEnum):
    DEVICE_REGISTERED = "DEVICE_REGISTERED"
    JOB_STARTED = "JOB_STARTED"
    STATUS_UPDATED = "STATUS_UPDATED"
    TELEMETRY_RECEIVED = "TELEMETRY_RECEIVED"
    WARNING_DETECTED = "WARNING_DETECTED"
    JOB_COMPLETED = "JOB_COMPLETED"
    DEVICE_FAILURE = "DEVICE_FAILURE"


class OperationalEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    event_id: UUID
    event_type: EventType
    source: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_.:/-]+$")
    device_id: str = Field(min_length=1, max_length=128)
    timestamp: datetime
    correlation_id: UUID
    schema_version: str = Field(pattern=r"^1\.\d+$")
    payload: dict[str, Any]

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_be_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a timezone")
        return value.astimezone(UTC)


class ArchivedEvent(BaseModel):
    model_config = ConfigDict(frozen=True)
    event: OperationalEvent
    received_at: datetime
    raw_payload: str
