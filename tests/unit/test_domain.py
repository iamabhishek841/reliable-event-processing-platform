from datetime import datetime

import pytest
from pydantic import ValidationError

from rep.application.retry import RetryPolicy
from rep.domain.events import OperationalEvent
from rep.domain.failures import PermanentProcessingError, TransientDependencyError, classify_failure
from rep.domain.state import FailureType, IllegalStateTransition, ProcessingRecord, ProcessingState


def test_event_rejects_unknown_fields_and_naive_timestamp(event: OperationalEvent) -> None:
    data = event.model_dump()
    data["timestamp"] = datetime(2026, 1, 1)
    data["unexpected"] = True
    with pytest.raises(ValidationError):
        OperationalEvent.model_validate(data)


def test_state_machine_accepts_expected_lifecycle(event: OperationalEvent) -> None:
    record = ProcessingRecord(event_id=event.event_id, correlation_id=event.correlation_id)
    for state in (
        ProcessingState.VALIDATED,
        ProcessingState.QUEUED,
        ProcessingState.PROCESSING,
        ProcessingState.SUCCEEDED,
    ):
        record.transition(state)
    assert record.state == ProcessingState.SUCCEEDED


def test_state_machine_rejects_illegal_transition(event: OperationalEvent) -> None:
    record = ProcessingRecord(event_id=event.event_id, correlation_id=event.correlation_id)
    with pytest.raises(IllegalStateTransition):
        record.transition(ProcessingState.SUCCEEDED)


@pytest.mark.parametrize(
    "terminal_state",
    [ProcessingState.SUCCEEDED, ProcessingState.DEAD_LETTERED],
)
def test_terminal_states_reject_direct_processing(
    event: OperationalEvent, terminal_state: ProcessingState
) -> None:
    record = ProcessingRecord(event_id=event.event_id, correlation_id=event.correlation_id)
    if terminal_state == ProcessingState.SUCCEEDED:
        for state in (
            ProcessingState.VALIDATED,
            ProcessingState.QUEUED,
            ProcessingState.PROCESSING,
            ProcessingState.SUCCEEDED,
        ):
            record.transition(state)
    else:
        for state in (
            ProcessingState.FAILED,
            ProcessingState.DEAD_LETTERED,
        ):
            record.transition(state)

    with pytest.raises(IllegalStateTransition):
        record.transition(ProcessingState.PROCESSING)


@pytest.mark.parametrize(
    ("error", "kind", "retryable"),
    [
        (TransientDependencyError("down"), FailureType.TRANSIENT_DEPENDENCY_FAILURE, True),
        (PermanentProcessingError("bad"), FailureType.PERMANENT_PROCESSING_FAILURE, False),
        (TimeoutError("slow"), FailureType.TIMEOUT, True),
        (RuntimeError("unknown"), FailureType.UNKNOWN_FAILURE, False),
    ],
)
def test_failure_classification(error: Exception, kind: FailureType, retryable: bool) -> None:
    assert classify_failure(error) == (kind, retryable)


def test_exponential_backoff_is_bounded() -> None:
    policy = RetryPolicy(initial_delay_seconds=2, multiplier=3, max_delay_seconds=10)
    assert [policy.delay_for(i) for i in range(1, 5)] == [2, 6, 10, 10]
    with pytest.raises(ValueError):
        policy.delay_for(0)
