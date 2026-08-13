# ADR-002: SQS as the durable asynchronous boundary

## Context
Intake must survive processor outages and absorb bursts.
## Decision
Use encrypted SQS with bounded receives and a DLQ.
## Alternatives considered
Kinesis and Kafka add ordering, retention, and operational complexity not currently required.
## Consequences
Ordering is not guaranteed and consumers must tolerate redelivery.
