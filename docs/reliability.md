# Reliability model

SQS provides at-least-once delivery. The first conditional state write for an event ID owns processing; a duplicate never repeats the business handler. A stable correlation ID connects intake, attempts, notifications, and recovery activity.

Retryable dependency errors and timeouts use bounded exponential backoff. Permanent and poison failures skip retries. Exhaustion is classified separately and moves the event to the DLQ. State transitions are explicit and illegal jumps fail fast.

Raw input is immutable because normalized models and business rules evolve. Keeping the original bytes supports debugging, audit, schema migration, incident review, and trustworthy replay. Replay is allowed only from failure states, validates the archived schema and identity, checks its cap, and records an audit entry before queueing the original event ID.

