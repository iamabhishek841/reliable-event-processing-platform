# ADR-005: Dead-letter and replay strategy

## Context
Poison events must stop consuming capacity without becoming invisible.
## Decision
Dead-letter after bounded delivery and require guarded, audited replay.
## Alternatives considered
Automatic infinite retry and blind bulk replay risk dependency overload and duplicate effects.
## Consequences
Recovery requires operator judgment and retained archive/state data.
