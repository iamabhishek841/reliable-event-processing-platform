# Operations runbook

## DLQ alarm

Check queue age and depth, then use `rep failures` and `rep inspect <event-id>`. Group by failure type and correlation ID. Fix a systemic dependency issue before replaying. Never purge the DLQ as the first response.

Use `rep failures --json` when feeding failure records into an incident script. `rep health` reports pending, dead-letter, and failed-record counts for the selected `REP_DATA_DIR`.

## Processing failures spike

Compare failure classification, Lambda errors, throttles, duration, and dependency health. Transient retries can increase load; pause intake or replay if downstream recovery is incomplete. Permanent errors usually require code or input remediation.

## Event appears stuck

Inspect its state and attempt timestamps. Compare the Step Functions execution with SQS visibility and Lambda logs using event and correlation IDs. A record in `PROCESSING` past the workflow timeout requires reconciliation before replay so a late worker cannot create a competing side effect.

## Replay procedure

Inspect the event, confirm the underlying cause is resolved, verify it remains dead-lettered, then run `rep replay <event-id> --actor <operator>`. Watch the new attempt and `replay_success`/failure metrics. Escalate repeated failures; do not bypass the replay cap.
