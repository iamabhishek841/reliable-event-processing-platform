from pathlib import Path

import pytest

from rep.application.retry import RetryPolicy
from rep.application.workflow import DuplicateEventConflict, EventWorkflow
from rep.domain.events import OperationalEvent
from rep.domain.failures import PermanentProcessingError, TransientDependencyError
from rep.domain.state import ProcessingRecord, ProcessingState
from rep.infrastructure.local import (
    FileArchiveStore,
    FileEventRepository,
    InMemoryEventQueue,
    InMemoryMetrics,
    InMemoryPublisher,
)
from rep.recovery.service import RecoveryService, ReplayRefused


def components(
    tmp_path: Path, processor: object
) -> tuple[
    EventWorkflow,
    FileEventRepository,
    FileArchiveStore,
    InMemoryEventQueue,
    InMemoryMetrics,
    InMemoryPublisher,
]:
    repository = FileEventRepository(tmp_path / "state")
    archive = FileArchiveStore(tmp_path / "archive")
    queue = InMemoryEventQueue()
    metrics = InMemoryMetrics()
    publisher = InMemoryPublisher()
    workflow = EventWorkflow(
        repository,
        queue,
        archive,
        metrics,
        publisher,
        processor,  # type: ignore[arg-type]
        RetryPolicy(max_attempts=3, initial_delay_seconds=0),
        sleeper=lambda _: None,
    )
    return workflow, repository, archive, queue, metrics, publisher


def test_success_archive_and_duplicate(tmp_path: Path, event: OperationalEvent) -> None:
    calls: list[int] = []
    workflow, repository, archive, _, metrics, _ = components(
        tmp_path, lambda _e, n: calls.append(n)
    )
    raw = event.model_dump_json()
    assert workflow.ingest(raw)[1] is False
    assert workflow.ingest(raw)[1] is True
    assert workflow.process_next().state == ProcessingState.SUCCEEDED  # type: ignore[union-attr]
    assert calls == [1]
    assert archive.load(event.event_id) == raw
    assert metrics.snapshot()["duplicate_events"] == 1
    assert repository.get(event.event_id).state == ProcessingState.SUCCEEDED  # type: ignore[union-attr]


def test_duplicate_event_id_rejects_changed_payload(
    tmp_path: Path, event: OperationalEvent
) -> None:
    workflow, repository, archive, queue, metrics, _ = components(
        tmp_path, lambda _e, _n: None
    )
    workflow.ingest(event.model_dump_json())
    conflicting = event.model_copy(update={"payload": {"status": "compromised"}})

    with pytest.raises(DuplicateEventConflict, match="different payload"):
        workflow.ingest(conflicting.model_dump_json())

    assert archive.load(event.event_id) == event.model_dump_json()
    assert repository.get(event.event_id).state == ProcessingState.QUEUED  # type: ignore[union-attr]
    assert len(queue.messages) == 1
    assert "duplicate_events" not in metrics.snapshot()


def test_duplicate_without_archive_is_rejected(tmp_path: Path, event: OperationalEvent) -> None:
    workflow, repository, _, queue, metrics, _ = components(tmp_path, lambda _e, _n: None)
    repository.create(
        ProcessingRecord(event_id=event.event_id, correlation_id=event.correlation_id)
    )

    with pytest.raises(DuplicateEventConflict, match="no immutable archive"):
        workflow.ingest(event.model_dump_json())

    assert len(queue.messages) == 0
    assert "duplicate_events" not in metrics.snapshot()


def test_transient_failure_retries_then_succeeds(tmp_path: Path, event: OperationalEvent) -> None:
    def processor(_event: OperationalEvent, attempt: int) -> None:
        if attempt < 3:
            raise TransientDependencyError("temporary")

    workflow, *_rest, metrics, _publisher = components(tmp_path, processor)
    workflow.ingest(event.model_dump_json())
    record = workflow.process_next()
    assert record is not None and record.state == ProcessingState.SUCCEEDED
    assert len(record.attempts) == 3
    assert metrics.snapshot()["retry_attempts"] == 2


def test_permanent_failure_dead_letters_and_replays(
    tmp_path: Path, event: OperationalEvent
) -> None:
    workflow, repository, archive, queue, metrics, publisher = components(
        tmp_path, lambda _e, _n: (_ for _ in ()).throw(PermanentProcessingError("invalid"))
    )
    workflow.ingest(event.model_dump_json())
    failed = workflow.process_next()
    assert failed is not None and failed.state == ProcessingState.DEAD_LETTERED
    assert queue.dead_letters() == [event]
    recovery = RecoveryService(repository, archive, queue, metrics, publisher, max_replays=1)
    replayed = recovery.replay(event.event_id, "on-call")
    assert replayed.state == ProcessingState.REPLAY_PENDING
    assert replayed.audit[0].actor == "on-call"
    second = workflow.process_next()
    assert second is not None and second.state == ProcessingState.DEAD_LETTERED
    with pytest.raises(ReplayRefused, match="maximum"):
        recovery.replay(event.event_id)


def test_immutable_archive_rejects_conflict(tmp_path: Path, event: OperationalEvent) -> None:
    archive = FileArchiveStore(tmp_path)
    archive.archive(event, event.model_dump_json())
    with pytest.raises(ValueError, match="immutable archive conflict"):
        archive.archive(event, "different")


def test_successful_replay_increments_metric(tmp_path: Path, event: OperationalEvent) -> None:
    should_fail = True

    def processor(_event: OperationalEvent, _attempt: int) -> None:
        if should_fail:
            raise PermanentProcessingError("first pass")

    workflow, repository, archive, queue, metrics, publisher = components(tmp_path, processor)
    workflow.ingest(event.model_dump_json())
    workflow.process_next()
    RecoveryService(repository, archive, queue, metrics, publisher).replay(event.event_id)
    should_fail = False
    assert workflow.process_next().state == ProcessingState.SUCCEEDED  # type: ignore[union-attr]
    assert metrics.snapshot()["replay_success"] == 1
