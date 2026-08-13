# Architecture

The synchronous boundary ends after validation, archival, idempotency creation, and queue submission. This keeps client latency independent of downstream processing. SQS triggers a workflow starter; Step Functions makes validation, state persistence, processing, retries, and classification visible execution stages. EventBridge is used only for lifecycle notifications consumed independently of the work queue.

```mermaid
sequenceDiagram
  participant Client
  participant Intake
  participant Archive
  participant State
  participant Queue
  participant Workflow
  Client->>Intake: versioned event
  Intake->>State: conditional create(event_id)
  alt first delivery
    Intake->>Archive: immutable raw JSON
    Intake->>Queue: enqueue
    Queue->>Workflow: at-least-once delivery
    Workflow->>State: attempts and transitions
  else duplicate
    Intake->>State: record duplicate metric
  end
```

## DynamoDB model

The table uses `event_id` as partition key and `record_type` as sort key. `STATE` contains current state, correlation ID, timestamps, replay count and last failure. `ATTEMPT#<n>` items hold append-only attempt facts; `AUDIT#<timestamp>` items hold operator actions. Primary access is point lookup by event ID. A production failure-list endpoint would add a sparse GSI keyed by state and updated time. Conditional `attribute_not_exists(event_id)` creates the idempotency owner.

SQS visibility is six minutes while the state machine timeout is five minutes and its processing Lambda timeout is one minute. The extra minute prevents another receive while the bounded workflow is still resolving. Four receives allow infrastructure-level redelivery without an unbounded poison-message loop.

