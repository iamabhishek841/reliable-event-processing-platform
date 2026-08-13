from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import UUID

import typer

from rep.infrastructure.local import (
    FileArchiveStore,
    FileEventQueue,
    FileEventRepository,
    FileMetrics,
    InMemoryPublisher,
)
from rep.recovery.service import RecoveryService, ReplayRefused

app = typer.Typer(
    help="Inspect failures and safely replay operational events.", no_args_is_help=True
)


def _root() -> Path:
    return Path(os.environ.get("REP_DATA_DIR", ".rep-local"))


def _components() -> tuple[FileEventRepository, FileArchiveStore, FileEventQueue, FileMetrics]:
    root = _root()
    return (
        FileEventRepository(root / "state"),
        FileArchiveStore(root / "archive"),
        FileEventQueue(root / "queue"),
        FileMetrics(root / "metrics.json"),
    )


def _service() -> RecoveryService:
    repository, archive, queue, metrics = _components()
    return RecoveryService(repository, archive, queue, metrics, InMemoryPublisher())


@app.command()
def status(event_id: UUID) -> None:
    """Show the current processing state for one event."""
    try:
        record = _service().inspect(event_id)
    except ReplayRefused as error:
        raise typer.BadParameter(str(error)) from error
    summary = f"{record.event_id} {record.state}"
    typer.echo(f"{summary} attempts={len(record.attempts)} replays={record.replay_count}")


@app.command()
def failures(json_output: bool = typer.Option(False, "--json")) -> None:
    """List locally recorded failed and dead-lettered events."""
    repository, _, _, _ = _components()
    records = repository.failures()
    if json_output:
        typer.echo(
            json.dumps(
                [
                    {
                        "event_id": str(record.event_id),
                        "correlation_id": str(record.correlation_id),
                        "state": record.state,
                        "failure_type": (
                            record.last_failure.failure_type if record.last_failure else None
                        ),
                        "attempts": len(record.attempts),
                        "replay_count": record.replay_count,
                        "updated_at": record.updated_at.isoformat(),
                    }
                    for record in records
                ],
                sort_keys=True,
            )
        )
        return
    for record in records:
        failure = record.last_failure.failure_type if record.last_failure else "unknown"
        typer.echo(
            f"{record.event_id} {record.state} {failure} correlation={record.correlation_id}"
        )


@app.command()
def inspect(event_id: UUID) -> None:
    """Print lifecycle, attempts, failure, and audit data."""
    try:
        typer.echo(_service().inspect(event_id).model_dump_json(indent=2))
    except ReplayRefused as error:
        raise typer.BadParameter(str(error)) from error


@app.command()
def replay(event_id: UUID, actor: str = typer.Option("local-operator")) -> None:
    """Request a guarded replay of a failed event."""
    try:
        record = _service().replay(event_id, actor)
    except ReplayRefused as error:
        raise typer.BadParameter(str(error)) from error
    typer.echo(f"replay queued for {event_id}; replay_count={record.replay_count}")


@app.command()
def health() -> None:
    """Report local state and queue health."""
    repository, _, queue, _ = _components()
    typer.echo(
        json.dumps(
            {
                "status": "ok",
                "failures": len(repository.failures()),
                "pending": queue.pending_count(),
                "dead_letters": len(queue.dead_letters()),
            },
            sort_keys=True,
        )
    )


@app.command()
def metrics() -> None:
    """Print locally persisted counters and observations."""
    _, _, _, sink = _components()
    typer.echo(json.dumps(sink.snapshot(), indent=2, sort_keys=True))
