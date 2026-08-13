from __future__ import annotations

import json
from typing import Any

from rep.domain.events import OperationalEvent


def handler(request: dict[str, Any], _context: object) -> dict[str, Any]:
    """Validate the API envelope; production adapters persist, archive and enqueue it."""
    raw = request.get("body", "{}")
    event = OperationalEvent.model_validate_json(raw)
    return {
        "statusCode": 202,
        "body": json.dumps({"event_id": str(event.event_id), "accepted": True}),
    }
