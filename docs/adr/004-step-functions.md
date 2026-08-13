# ADR-004: Step Functions orchestration

## Context
Retries, catches, and partial workflow failures need operator visibility.
## Decision
Model validation, persistence, processing, and classification as workflow stages.
## Alternatives considered
Pure choreography reduces transition cost but makes end-to-end state harder to inspect.
## Consequences
Workflow transitions have cost and the state payload must remain bounded.
