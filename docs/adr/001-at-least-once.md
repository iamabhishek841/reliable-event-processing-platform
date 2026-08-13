# ADR-001: At-least-once delivery and idempotency

## Context
Queue redelivery is unavoidable around crashes and lost acknowledgements.
## Decision
Use stable event IDs and conditional state creation so consumers are idempotent.
## Alternatives considered
Exactly-once claims and best-effort deduplication were rejected as misleading or unsafe.
## Consequences
Handlers must make side effects conditional; duplicates remain observable.
