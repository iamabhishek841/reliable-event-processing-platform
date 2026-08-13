from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ProcessingState(StrEnum):
    RECEIVED = "RECEIVED"
    VALIDATED = "VALIDATED"
    QUEUED = "QUEUED"
    PROCESSING = "PROCESSING"
    RETRYING = "RETRYING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    DEAD_LETTERED = "DEAD_LETTERED"
    REPLAY_PENDING = "REPLAY_PENDING"


ALLOWED_TRANSITIONS: dict[ProcessingState, frozenset[ProcessingState]] = {
    ProcessingState.RECEIVED: frozenset({ProcessingState.VALIDATED, ProcessingState.FAILED}),
    ProcessingState.VALIDATED: frozenset({ProcessingState.QUEUED, ProcessingState.FAILED}),
    ProcessingState.QUEUED: frozenset({ProcessingState.PROCESSING}),
    ProcessingState.PROCESSING: frozenset(
        {ProcessingState.SUCCEEDED, ProcessingState.RETRYING, ProcessingState.FAILED}
    ),
    ProcessingState.RETRYING: frozenset(
        {ProcessingState.PROCESSING, ProcessingState.DEAD_LETTERED}
    ),
    ProcessingState.FAILED: frozenset(
        {ProcessingState.DEAD_LETTERED, ProcessingState.REPLAY_PENDING}
    ),
    ProcessingState.DEAD_LETTERED: frozenset({ProcessingState.REPLAY_PENDING}),
    ProcessingState.REPLAY_PENDING: frozenset({ProcessingState.QUEUED}),
    ProcessingState.SUCCEEDED: frozenset(),
}


class IllegalStateTransition(ValueError):
    pass


class FailureType(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    TRANSIENT_DEPENDENCY_FAILURE = "TRANSIENT_DEPENDENCY_FAILURE"
    PERMANENT_PROCESSING_FAILURE = "PERMANENT_PROCESSING_FAILURE"
    TIMEOUT = "TIMEOUT"
    POISON_MESSAGE = "POISON_MESSAGE"
    RETRY_EXHAUSTED = "RETRY_EXHAUSTED"
    UNKNOWN_FAILURE = "UNKNOWN_FAILURE"


class Failure(BaseModel):
    model_config = ConfigDict(frozen=True)
    failure_type: FailureType
    message: str = Field(max_length=500)
    retryable: bool
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    attempt: int = Field(ge=1)
    context: dict[str, str] = Field(default_factory=dict)


class Attempt(BaseModel):
    model_config = ConfigDict(frozen=True)
    number: int = Field(ge=1)
    started_at: datetime
    completed_at: datetime | None = None
    failure: Failure | None = None


class AuditEntry(BaseModel):
    model_config = ConfigDict(frozen=True)
    action: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    actor: str
    details: dict[str, Any] = Field(default_factory=dict)


class ProcessingRecord(BaseModel):
    event_id: UUID
    correlation_id: UUID
    state: ProcessingState = ProcessingState.RECEIVED
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    attempts: list[Attempt] = Field(default_factory=list)
    replay_count: int = 0
    last_failure: Failure | None = None
    audit: list[AuditEntry] = Field(default_factory=list)

    def transition(self, target: ProcessingState) -> None:
        if target not in ALLOWED_TRANSITIONS[self.state]:
            raise IllegalStateTransition(f"cannot transition from {self.state} to {target}")
        self.state = target
        self.updated_at = datetime.now(UTC)
