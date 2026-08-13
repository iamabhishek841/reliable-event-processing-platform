from __future__ import annotations

from uuid import UUID

from pydantic import ValidationError

from rep.application.ports import (
    ArchiveStore,
    EventPublisher,
    EventQueue,
    EventRepository,
    MetricsSink,
)
from rep.domain.events import OperationalEvent
from rep.domain.state import AuditEntry, ProcessingRecord, ProcessingState


class ReplayRefused(ValueError):
    pass


class RecoveryService:
    def __init__(
        self,
        repository: EventRepository,
        archive: ArchiveStore,
        queue: EventQueue,
        metrics: MetricsSink,
        publisher: EventPublisher,
        max_replays: int = 3,
    ) -> None:
        self.repository = repository
        self.archive = archive
        self.queue = queue
        self.metrics = metrics
        self.publisher = publisher
        self.max_replays = max_replays

    def inspect(self, event_id: UUID) -> ProcessingRecord:
        record = self.repository.get(event_id)
        if record is None:
            raise ReplayRefused("event does not exist")
        return record

    def replay(self, event_id: UUID, actor: str = "local-operator") -> ProcessingRecord:
        record = self.inspect(event_id)
        if record.state not in {ProcessingState.FAILED, ProcessingState.DEAD_LETTERED}:
            raise ReplayRefused(f"state {record.state} is not replayable")
        if record.replay_count >= self.max_replays:
            raise ReplayRefused("maximum replay attempts reached")
        raw = self.archive.load(event_id)
        if raw is None:
            raise ReplayRefused("immutable source event is missing")
        try:
            event = OperationalEvent.model_validate_json(raw)
        except ValidationError as error:
            raise ReplayRefused("archived event no longer passes schema validation") from error
        if event.event_id != event_id:
            raise ReplayRefused("archive identity mismatch")
        record.transition(ProcessingState.REPLAY_PENDING)
        record.replay_count += 1
        record.audit.append(
            AuditEntry(
                action="REPLAY_REQUESTED",
                actor=actor,
                details={"replay_number": record.replay_count, "original_event_id": str(event_id)},
            )
        )
        self.repository.save(record)
        self.queue.send(event)
        self.metrics.increment("replay_attempts")
        self.publisher.publish("event.replayed", event, {"replay_number": record.replay_count})
        return record
