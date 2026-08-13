from __future__ import annotations

from typing import Any

from rep.domain.events import OperationalEvent


def validate(event: dict[str, Any], _context: object) -> dict[str, Any]:
    return OperationalEvent.model_validate(event).model_dump(mode="json")


def persist(event: dict[str, Any], _context: object) -> dict[str, Any]:
    return event


def process(event: dict[str, Any], _context: object) -> dict[str, Any]:
    return event


def failure(event: dict[str, Any], _context: object) -> dict[str, Any]:
    return event
