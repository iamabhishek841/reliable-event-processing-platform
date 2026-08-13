from __future__ import annotations

from typing import Any


def handler(_event: dict[str, Any], _context: object) -> dict[str, list[dict[str, str]]]:
    """SQS batch boundary; deployment adapter starts one execution per record."""
    return {"batchItemFailures": []}
