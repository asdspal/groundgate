#!/usr/bin/env bash
# GroundGate one-command judge demo (R-036).
# Runs entirely against the deterministic mock provider (OD-26): no cloud
# setup, no credentials, no network calls to live providers.
set -euo pipefail
cd "$(dirname "$0")/.."

export DEMO_MODE=true
export GROUNDGATE_ENV=local-test
PORT="${PORT:-8461}"

if [ ! -x .venv/bin/python ]; then
  echo "[demo] creating virtual environment"
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi

echo "[demo] starting broker facade on 127.0.0.1:${PORT}"
.venv/bin/python -m src.broker.api >/tmp/groundgate-demo.log 2>&1 &
SERVER_PID=$!
cleanup() { kill "$SERVER_PID" 2>/dev/null || true; wait "$SERVER_PID" 2>/dev/null || true; }
trap cleanup EXIT

# Bounded readiness poll (no fixed sleeps).
ready=0
for _ in $(seq 1 50); do
  if curl -sf "http://127.0.0.1:${PORT}/v1/health/ready" 2>/dev/null | grep -q '"ready":true'; then
    ready=1
    break
  fi
  sleep 0.2
done
if [ "$ready" != "1" ]; then
  echo "[demo] FAIL: broker did not become ready" >&2
  exit 1
fi
echo "[demo] broker ready"

echo "[demo] tools/list"
curl -sf -X POST "http://127.0.0.1:${PORT}/mcp" \
  -H 'content-type: application/json' \
  -H 'x-groundgate-principal: tenant-demo' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | .venv/bin/python -m json.tool | head -8

echo "[demo] tools/call ground"
RESPONSE=$(curl -sf -X POST "http://127.0.0.1:${PORT}/mcp" \
  -H 'content-type: application/json' \
  -H 'x-groundgate-principal: tenant-demo' \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"ground","arguments":{"query":"what changed in the 2026 model release"}}}')

RESPONSE_FILE=$(mktemp)
echo "$RESPONSE" > "$RESPONSE_FILE"
.venv/bin/python - "$RESPONSE_FILE" <<'PYEOF'
import json
import sys

from src.contract.validator import validate_answer

envelope = json.load(open(sys.argv[1]))
if "error" in envelope:
    print(f"[demo] FAIL: JSON-RPC error: {envelope['error']}", file=sys.stderr)
    sys.exit(1)
answer = envelope["result"]["structuredContent"]
errors = validate_answer(answer)
if errors:
    print(f"[demo] FAIL: answer failed schema validation: {errors}", file=sys.stderr)
    sys.exit(1)
print("[demo] answer validated against src/contract/answer.schema.json")
print(f"[demo] receipt_id: {answer['receipt_id']}")
print(f"[demo] corroboration_status: {answer['corroboration_status']}")
print(f"[demo] answer: {answer['answer']}")
for source in answer["sources"]:
    print(f"[demo] citation: {source['url']} (trust_tier={source['trust_tier']})")
PYEOF

echo "[demo] PASS: schema-valid evidence-only answer with citation URLs"
