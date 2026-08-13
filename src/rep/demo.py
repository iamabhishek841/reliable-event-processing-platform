from __future__ import annotations

import argparse
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from pydantic import ValidationError

from rep.application.retry import RetryPolicy
from rep.application.workflow import EventWorkflow
from rep.domain.events import EventType, OperationalEvent
from rep.domain.failures import PermanentProcessingError, TransientDependencyError
from rep.infrastructure.local import (
    FileArchiveStore,
    FileEventRepository,
    InMemoryEventQueue,
    InMemoryMetrics,
    InMemoryPublisher,
)
from rep.recovery.service import RecoveryService


def event() -> OperationalEvent:
    return OperationalEvent(
        event_id=uuid5(NAMESPACE_URL, "rep-demo-event"),
        event_type=EventType.STATUS_UPDATED,
        source="demo.client",
        device_id="device-42",
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        correlation_id=uuid5(NAMESPACE_URL, "rep-demo-correlation"),
        schema_version="1.0",
        payload={"status": "healthy"},
    )


def run(scenario: str) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix="rep-demo-") as directory:
        root = Path(directory)
        repository = FileEventRepository(root / "state")
        archive = FileArchiveStore(root / "archive")
        queue = InMemoryEventQueue()
        metrics = InMemoryMetrics()
        publisher = InMemoryPublisher()
        calls = 0

        def processor(_event: OperationalEvent, attempt: int) -> None:
            nonlocal calls
            calls += 1
            if scenario == "transient" and attempt < 3:
                raise TransientDependencyError("simulated dependency outage")
            if scenario in {"permanent", "replay"}:
                raise PermanentProcessingError("simulated invalid operation")

        workflow = EventWorkflow(
            repository,
            queue,
            archive,
            metrics,
            publisher,
            processor,
            RetryPolicy(max_attempts=3, initial_delay_seconds=0),
            sleeper=lambda _: None,
        )
        item = event()
        raw = item.model_dump_json()
        if scenario == "malformed":
            try:
                workflow.ingest('{"event_id":"broken"}')
            except ValidationError:
                return {"scenario": scenario, "result": "validation_rejected"}
        workflow.ingest(raw)
        if scenario == "duplicate":
            workflow.ingest(raw)
        result = workflow.process_next()
        if scenario == "replay":
            recovery = RecoveryService(repository, archive, queue, metrics, publisher)
            recovery.replay(item.event_id)
            result = workflow.process_next()
        return {
            "scenario": scenario,
            "event_id": str(item.event_id),
            "state": result.state if result else None,
            "processor_calls": calls,
            "metrics": metrics.snapshot(),
        }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "scenario",
        choices=["success", "duplicate", "transient", "permanent", "malformed", "replay"],
    )
    args = parser.parse_args()
    print(json.dumps(run(args.scenario), indent=2, default=str, sort_keys=True))


if __name__ == "__main__":
    main()
