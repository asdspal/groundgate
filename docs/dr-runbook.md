# DR-1 runbook: receipt store restore drill

## Targets (srd.md section 14)
- RTO: 1 hour. RPO: 5 minutes (DynamoDB point-in-time recovery).

## Local drill (what `tests/dr/restore_drill.sh` does)
1. Creates a scratch copy of the receipt table in DynamoDB Local - never the live table.
2. Seeds a receipt into the source, copies it into the scratch table (the restore step).
3. Writes `tests/dr/dr_result.json` with the measured wall clock and snapshot age.

The pytest layer then asserts the four drill properties: readability, evidence
availability with citation URLs preserved, hash-chain/signature validation with a
one-byte tamper invalidating, and wall clock inside RTO with receipt age inside RPO.

## Deployed variant (manual steps)
1. `aws dynamodb restore-table-to-point-in-time --source-table-name groundgate-dev-receipts --target-table-name groundgate-dev-receipts-dr-scratch --use-latest-restorable-time`
2. Wait for table status ACTIVE; record the wall clock from restore request to ACTIVE.
3. Run the same four assertions against the scratch table.
4. Delete the scratch table. Never restore over the live table.
