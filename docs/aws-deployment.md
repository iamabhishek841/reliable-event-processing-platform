# AWS deployment (future)

Deployment is intentionally not part of CI. In an approved test account, configure AWS credentials, review `cdk diff`, bootstrap the target account if needed, package application dependencies, and run `cdk deploy`. Record the account/region and validate API intake, archive objects, state writes, retries, DLQ alarms, and replay permissions. Deployment can incur AWS charges and has not been run for this repository.

