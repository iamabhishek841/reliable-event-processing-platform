from __future__ import annotations

import json
from collections import deque
from pathlib import Path
from typing import Any
from uuid import UUID

from rep.domain.events import OperationalEvent
from rep.domain.state import ProcessingRecord, ProcessingState


class FileEventRepository:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, event_id: UUID) -> Path:
        return self.root / f"{event_id}.json"

    def create(self, record: ProcessingRecord) -> bool:
        path = self._path(record.event_id)
        try:
            with path.open("x", encoding="utf-8") as handle:
                handle.write(record.model_dump_json(indent=2))
        except FileExistsError:
            return False
        return True

    def get(self, event_id: UUID) -> ProcessingRecord | None:
        path = self._path(event_id)
        if not path.exists():
            return None
        return ProcessingRecord.model_validate_json(path.read_text(encoding="utf-8"))

    def save(self, record: ProcessingRecord) -> None:
        path = self._path(record.event_id)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(record.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(path)

    def failures(self) -> list[ProcessingRecord]:
        failed = {ProcessingState.FAILED, ProcessingState.DEAD_LETTERED}
        records = [
            ProcessingRecord.model_validate_json(path.read_text(encoding="utf-8"))
            for path in self.root.glob("*.json")
        ]
        return sorted(
            (record for record in records if record.state in failed), key=lambda r: r.updated_at
        )


class FileArchiveStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def archive(self, event: OperationalEvent, raw_payload: str) -> None:
        path = self.root / f"{event.event_id}.json"
        try:
            with path.open("x", encoding="utf-8") as handle:
                handle.write(raw_payload)
        except FileExistsError:
            existing = path.read_text(encoding="utf-8")
            if existing != raw_payload:
                raise ValueError("immutable archive conflict for existing event_id") from None

    def load(self, event_id: UUID) -> str | None:
        path = self.root / f"{event_id}.json"
        return path.read_text(encoding="utf-8") if path.exists() else None


class InMemoryEventQueue:
    def __init__(self) -> None:
        self.messages: deque[OperationalEvent] = deque()
        self.dlq: list[OperationalEvent] = []

    def send(self, event: OperationalEvent) -> None:
        self.messages.append(event)

    def receive(self) -> OperationalEvent | None:
        return self.messages.popleft() if self.messages else None

    def dead_letter(self, event: OperationalEvent) -> None:
        self.dlq.append(event)

    def dead_letters(self) -> list[OperationalEvent]:
        return list(self.dlq)


class FileEventQueue:
    def __init__(self, root: Path) -> None:
        self.pending = root / "pending"
        self.dead = root / "dead"
        self.pending.mkdir(parents=True, exist_ok=True)
        self.dead.mkdir(parents=True, exist_ok=True)

    def send(self, event: OperationalEvent) -> None:
        path = self.pending / f"{event.event_id}.json"
        path.write_text(event.model_dump_json(), encoding="utf-8")

    def receive(self) -> OperationalEvent | None:
        paths = sorted(self.pending.glob("*.json"), key=lambda path: path.stat().st_mtime)
        if not paths:
            return None
        path = paths[0]
        event = OperationalEvent.model_validate_json(path.read_text(encoding="utf-8"))
        path.unlink()
        return event

    def dead_letter(self, event: OperationalEvent) -> None:
        (self.dead / f"{event.event_id}.json").write_text(event.model_dump_json(), encoding="utf-8")

    def dead_letters(self) -> list[OperationalEvent]:
        return [
            OperationalEvent.model_validate_json(path.read_text(encoding="utf-8"))
            for path in sorted(self.dead.glob("*.json"))
        ]

    def pending_count(self) -> int:
        return sum(1 for _ in self.pending.glob("*.json"))


class InMemoryMetrics:
    def __init__(self) -> None:
        self.values: dict[str, float] = {}

    def increment(self, name: str, value: int = 1) -> None:
        self.values[name] = self.values.get(name, 0) + value

    def observe(self, name: str, value: float) -> None:
        self.values[name] = value

    def snapshot(self) -> dict[str, float]:
        return dict(self.values)


class InMemoryPublisher:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def publish(self, detail_type: str, event: OperationalEvent, detail: dict[str, Any]) -> None:
        self.events.append({"detail_type": detail_type, "event_id": str(event.event_id), **detail})


class FileMetrics(InMemoryMetrics):
    def __init__(self, path: Path) -> None:
        super().__init__()
        self.path = path
        if path.exists():
            self.values = {k: float(v) for k, v in json.loads(path.read_text()).items()}

    def _flush(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.values, indent=2, sort_keys=True))

    def increment(self, name: str, value: int = 1) -> None:
        super().increment(name, value)
        self._flush()

    def observe(self, name: str, value: float) -> None:
        super().observe(name, value)
        self._flush()
