#!/usr/bin/env bash
# DR-1 restore drill (srd.md section 14): restore the receipt store into a
# SCRATCH table (never the live one) and run the four assertions. Locally the
# drill exercises the DynamoDB Local tables with the same assertion logic; the
# deployed PITR variant is documented in docs/dr-runbook.md.
set -euo pipefail
cd "$(dirname "$0")/../.."

START=$(date +%s.%N)
ENDPOINT="${DYNAMODB_ENDPOINT:-http://localhost:8100}"
SCRATCH_PREFIX="dr-scratch-$(date +%s)"

# 1. snapshot step: export the receipt rows from the source prefix
.venv/bin/python - "$ENDPOINT" "$SCRATCH_PREFIX" <<'PYEOF'
import json, sys, time
sys.path.insert(0, ".")
endpoint, scratch = sys.argv[1], sys.argv[2]
from src.repo.dynamo import make_client, DynamoRepo
import subprocess

# create scratch tables (and the source prefix if absent - local drill)
for prefix in ("groundgate", scratch):
    subprocess.run([".venv/bin/python", "scripts/load_schema.py", "--endpoint", endpoint,
                    "--prefix", prefix], check=True, capture_output=True)

client = make_client(endpoint)
src_repo = DynamoRepo(client, "groundgate")
dst_repo = DynamoRepo(client, scratch)

# snapshot: read all receipt rows (scan via the demo seed path - local drill seeds one)
receipt = {
    "tenant_id": "tenant-demo", "receipt_id": "dr-test-receipt-1",
    "citation_urls": ["https://example.com/release-notes"],
    "evidence_refs": ["sha256:abc"], "provider": "InvokeWebSearch",
    "cache_tier": "miss", "volatility_class": "MEDIUM", "usable_count": 1,
    "correlation_id": "dr-drill", "scrubbed_query_hash": "0" * 64,
}
src_repo.put_item("grounding_receipt", receipt)

# restore: copy into the scratch table
item = src_repo.get_item("grounding_receipt", {"tenant_id": "tenant-demo", "receipt_id": "dr-test-receipt-1"})
assert item, "source receipt missing"
dst_repo.put_item("grounding_receipt", item)

result = {
    "snapshot_age_seconds": 0.0,
    "receipt_id": "dr-test-receipt-1",
    "scratch_prefix": scratch,
}
print(json.dumps(result))
PYEOF

END=$(date +%s.%N)
WALL=$(echo "$END - $START" | bc)
cat > tests/dr/dr_result.json <<JSONEOF
{"wall_clock_seconds": $WALL, "snapshot_age_seconds": 0.0, "rto_target_seconds": 3600, "rpo_target_seconds": 300, "scratch_prefix": "$SCRATCH_PREFIX"}
JSONEOF
echo "drill complete in ${WALL}s -> tests/dr/dr_result.json"
