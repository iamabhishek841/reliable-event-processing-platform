# ADR-006: Immutable S3 archive

## Context
Normalized representations and schemas can change after intake.
## Decision
Preserve original request bytes in a versioned, private, encrypted S3 bucket.
## Alternatives considered
Storing only normalized DynamoDB state loses forensic input; mutable objects weaken auditability.
## Consequences
Retention and privacy policies must govern storage cost and deletion.
