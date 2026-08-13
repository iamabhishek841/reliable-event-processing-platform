from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime

from rep.application.ports import (
    ArchiveStore,
    EventPublisher,
    EventQueue,
    EventRepository,
    MetricsSink,
)
from rep.application.retry import RetryPolicy
from rep.domain.events import OperationalEvent
from rep.domain.failures import classify_failure
from rep.domain.state import Attempt, Failure, FailureType, ProcessingRecord, ProcessingState
from rep.observability.logging import log

Processor = Callable[[OperationalEvent, int], None]
Sleeper = Callable[[float], None]


class DuplicateEventConflict(ValueError):
    """Raised when an event ID is reused for a different immutable payload."""


class EventWorkflow:
    def __init__(
        self,
        repository: EventRepository,
        queue: EventQueue,
        archive: ArchiveStore,
        metrics: MetricsSink,
        publisher: EventPublisher,
        processor: Processor,
        retry_policy: RetryPolicy | None = None,
        sleeper: Sleeper = time.sleep,
        logger: logging.Logger | None = None,
    ) -> None:
        self.repository = repository
        self.queue = queue
        self.archive = archive
        self.metrics = metrics
        self.publisher = publisher
        self.processor = processor
        self.retry_policy = retry_policy or RetryPolicy()
        self.sleeper = sleeper
        self.logger = logger or logging.getLogger("rep")

    def ingest(self, raw_payload: str) -> tuple[OperationalEvent, bool]:
        event = OperationalEvent.model_validate_json(raw_payload)
        self.metrics.increment("events_received")
        record = ProcessingRecord(event_id=event.event_id, correlation_id=event.correlation_id)
        if not self.repository.create(record):
            archived_payload = self.archive.load(event.event_id)
            if archived_payload is None:
                raise DuplicateEventConflict("duplicate event has no immutable archive")
            if archived_payload != raw_payload:
                raise DuplicateEventConflict("event_id already belongs to a different payload")
            self.metrics.increment("duplicate_events")
            log(
                self.logger,
                logging.INFO,
                "duplicate event ignored",
                event_id=event.event_id,
                correlation_id=event.correlation_id,
                event_type=event.event_type,
            )
            return event, True
        self.archive.archive(event, raw_payload)
        record.transition(ProcessingState.VALIDATED)
        record.transition(ProcessingState.QUEUED)
        self.repository.save(record)
        self.queue.send(event)
        log(
            self.logger,
            logging.INFO,
            "event queued",
            event_id=event.event_id,
            correlation_id=event.correlation_id,
            event_type=event.event_type,
        )
        return event, False

    def process_next(self) -> ProcessingRecord | None:
        event = self.queue.receive()
        if event is None:
            return None
        record = self.repository.get(event.event_id)
        if record is None:
            raise RuntimeError("queued event has no processing record")
        if record.state == ProcessingState.SUCCEEDED:
            self.metrics.increment("duplicate_events")
            return record
        is_replay = record.state == ProcessingState.REPLAY_PENDING
        if record.state == ProcessingState.REPLAY_PENDING:
            record.transition(ProcessingState.QUEUED)
        started = time.perf_counter()
        for attempt_number in range(1, self.retry_policy.max_attempts + 1):
            if record.state in {ProcessingState.QUEUED, ProcessingState.RETRYING}:
                record.transition(ProcessingState.PROCESSING)
            attempt_started = datetime.now(UTC)
            try:
                self.processor(event, attempt_number)
            except Exception as error:  # application boundary intentionally classifies failures
                failure_type, retryable = classify_failure(error)
                failure = Failure(
                    failure_type=failure_type,
                    message=str(error)[:500],
                    retryable=retryable,
                    attempt=attempt_number,
                )
                record.attempts.append(
                    Attempt(
                        number=attempt_number,
                        started_at=attempt_started,
                        completed_at=datetime.now(UTC),
                        failure=failure,
                    )
                )
                record.last_failure = failure
                self.metrics.increment("events_failed")
                if retryable and attempt_number < self.retry_policy.max_attempts:
                    record.transition(ProcessingState.RETRYING)
                    self.metrics.increment("retry_attempts")
                    self.repository.save(record)
                    delay = self.retry_policy.delay_for(attempt_number)
                    log(
                        self.logger,
                        logging.WARNING,
                        "event processing retry scheduled",
                        event_id=event.event_id,
                        correlation_id=event.correlation_id,
                        attempt=attempt_number,
                        failure_type=failure_type,
                        delay_seconds=delay,
                    )
                    self.sleeper(delay)
                    continue
                record.transition(ProcessingState.FAILED)
                if retryable:
                    record.last_failure = failure.model_copy(
                        update={"failure_type": FailureType.RETRY_EXHAUSTED}
                    )
                record.transition(ProcessingState.DEAD_LETTERED)
                self.queue.dead_letter(event)
                self.metrics.increment("dead_lettered_events")
                self.publisher.publish(
                    "event.dead_lettered", event, {"failure_type": record.last_failure.failure_type}
                )
                log(
                    self.logger,
                    logging.ERROR,
                    "event dead-lettered",
                    event_id=event.event_id,
                    correlation_id=event.correlation_id,
                    attempt=attempt_number,
                    failure_type=record.last_failure.failure_type,
                )
                self.repository.save(record)
                return record
            record.attempts.append(
                Attempt(
                    number=attempt_number,
                    started_at=attempt_started,
                    completed_at=datetime.now(UTC),
                )
            )
            record.last_failure = None
            record.transition(ProcessingState.SUCCEEDED)
            self.metrics.increment("events_processed")
            self.metrics.increment("events_succeeded")
            if is_replay:
                self.metrics.increment("replay_success")
            self.metrics.observe("processing_latency", (time.perf_counter() - started) * 1000)
            self.publisher.publish("processing.succeeded", event, {})
            log(
                self.logger,
                logging.INFO,
                "event processing succeeded",
                event_id=event.event_id,
                correlation_id=event.correlation_id,
                attempt=attempt_number,
                replay=is_replay,
            )
            self.repository.save(record)
            return record
        raise AssertionError("retry loop must terminate")
