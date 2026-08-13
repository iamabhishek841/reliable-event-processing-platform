# ADR-003: DynamoDB processing-state model

## Context
Processing needs low-contention event-key state and conditional writes.
## Decision
Keep state, attempts, and audit entries in one event-partitioned table.
## Alternatives considered
A relational database improves ad hoc queries but adds connection and scaling concerns.
## Consequences
Access patterns and secondary indexes must be designed in advance.
