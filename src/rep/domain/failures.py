from __future__ import annotations

from rep.domain.state import FailureType


class ProcessingError(Exception):
    failure_type = FailureType.UNKNOWN_FAILURE
    retryable = False


class TransientDependencyError(ProcessingError):
    failure_type = FailureType.TRANSIENT_DEPENDENCY_FAILURE
    retryable = True


class PermanentProcessingError(ProcessingError):
    failure_type = FailureType.PERMANENT_PROCESSING_FAILURE


class PoisonMessageError(ProcessingError):
    failure_type = FailureType.POISON_MESSAGE


def classify_failure(error: Exception) -> tuple[FailureType, bool]:
    if isinstance(error, ProcessingError):
        return error.failure_type, error.retryable
    if isinstance(error, TimeoutError):
        return FailureType.TIMEOUT, True
    return FailureType.UNKNOWN_FAILURE, False
