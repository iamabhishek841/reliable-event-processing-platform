# Reliable Event Processing Platform

A fault-tolerant event intake, processing, and recovery system for operational workloads.

Python • AWS • Lambda • SQS • Step Functions • DynamoDB • S3 • EventBridge • CloudWatch • CDK

## Overview

Clients and devices often retry requests, queues redeliver messages, dependencies fail, and some inputs can never succeed. This project treats those conditions as normal system behavior. It accepts versioned operational events, preserves the original input, processes asynchronously, and records enough lifecycle data for an operator to understand and safely recover failures.

## Architecture

```mermaid
flowchart LR
    C[Client] --> API[API Gateway]
    API --> I[Ingestion Lambda]
    I --> A[(S3 raw archive)]
    I --> Q[SQS]
    Q --> SF[Step Functions]
    SF --> P[Processing Lambdas]
    P --> D[(DynamoDB state)]
    P --> E[EventBridge]
    SF -->|exhausted| DLQ[SQS DLQ]
    DLQ --> R[Recovery Control Plane]
    R -->|guarded replay| Q
    P --> CW[CloudWatch]
```

The local workflow implements the same boundaries with filesystem state/archive and an in-memory or filesystem queue. See [the detailed architecture](docs/architecture.md).

## Why this exists

Operational events affect real device and job state. Losing one is unacceptable; performing its side effect twice can be just as harmful. The design therefore separates durable intake from processing and makes event identity, transition validation, attempt history, failure classification, and recovery first-class concepts.

## Event lifecycle

`RECEIVED → VALIDATED → QUEUED → PROCESSING → SUCCEEDED`. The original JSON is archived before queueing. A conditional create on `event_id` wins once; later deliveries increment `duplicate_events` without invoking business processing.

## Failure lifecycle

Retryable failures move through `RETRYING` with bounded exponential backoff. Permanent failures and exhausted retries become `DEAD_LETTERED`. An operator inspects the archived input and state before requesting `REPLAY_PENDING → QUEUED`.

## Reliability model

The delivery contract is **at least once with idempotent consumers**, not exactly once. SQS can redeliver after a worker crash, and a response can be lost after a side effect. Stable event IDs and conditional state creation stop duplicate business execution. Retries are bounded, poison messages are isolated, and replay is an audited state transition.

Replay verifies that the event and immutable archive exist, the record is failed or dead-lettered, the archived schema and identity are valid, and the replay limit has not been reached. It preserves the original event ID and correlation ID and records actor, time, replay number, and a metric. Succeeded or unknown events are refused.

## Recovery Control Plane

```bash
rep status 8c532db7-06d8-4dbf-b7a6-d61afc724159
rep failures
rep inspect 8c532db7-06d8-4dbf-b7a6-d61afc724159
rep replay 8c532db7-06d8-4dbf-b7a6-d61afc724159 --actor on-call
rep health
rep metrics
```

`REP_DATA_DIR` selects local state; it defaults to `.rep-local`.

## Local demo

Python 3.12 is required. No AWS credentials are needed.

```bash
python -m venv .venv
. .venv/bin/activate
make install
make demo
```

## Failure simulations

`make demo-duplicate`, `make demo-transient-failure`, `make demo-permanent-failure`, `make demo-malformed`, and `make demo-replay` run deterministic scenarios in temporary directories. No sleep or external service is involved.

## Testing

Run `make check` for Ruff, strict mypy, pytest, and CDK synthesis. `make coverage` prints the measured local report. Tests cover schemas, transitions, classification, backoff, idempotency, archive immutability, retries, DLQ, replay guards, and CDK resources.

## AWS architecture

API Gateway validates the request envelope; Lambda performs intake and processing; S3 preserves raw input; SQS is the durable load-leveling boundary; Step Functions exposes retry/catch stages; DynamoDB stores conditional idempotency and lifecycle records; EventBridge emits lifecycle notifications; CloudWatch provides logs, metrics, alarms, and a dashboard. IAM grants are resource-specific except `cloudwatch:PutMetricData`, whose API requires `Resource: *`; its namespace is restricted by condition.

## Security

The archive blocks public access, requires TLS, uses managed encryption, retains versions, and is retained on stack deletion. Queues are encrypted. DynamoDB uses AWS-managed encryption and point-in-time recovery. API validation rejects incomplete envelopes. Configuration comes from environment variables; credentials and `.env` files are ignored.

## Infrastructure and deployment

AWS CDK definitions live under `infra/cdk`; `make cdk-synth` performs local template validation. Infrastructure is designed for AWS deployment, but the repository's default development workflow runs locally without AWS credentials. No AWS deployment has been performed or is claimed. Future steps are in [docs/aws-deployment.md](docs/aws-deployment.md).

## Trade-offs

DynamoDB fits event-key conditional writes and predictable access patterns better than relational joins, but lifecycle history must be modeled deliberately. Step Functions makes retries and failure paths inspectable at the cost of per-transition overhead. SQS is a simpler durable work queue than Kafka or Kinesis when ordering and long retention are not requirements. Local adapters were chosen over LocalStack to keep the feedback loop deterministic; they do not emulate every AWS failure mode.

## Future work

- Package fully implemented AWS data-plane adapters into Lambda deployment artifacts.
- Add authenticated recovery API endpoints with approval policy for production replay.
- Validate quotas, alarms, and failure injection in a dedicated AWS test account.

