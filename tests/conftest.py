from datetime import UTC, datetime
from uuid import uuid4

import pytest

from rep.domain.events import EventType, OperationalEvent


@pytest.fixture
def event() -> OperationalEvent:
    return OperationalEvent(
        event_id=uuid4(),
        event_type=EventType.STATUS_UPDATED,
        source="test.service",
        device_id="device-1",
        timestamp=datetime.now(UTC),
        correlation_id=uuid4(),
        schema_version="1.0",
        payload={"status": "ready"},
    )
