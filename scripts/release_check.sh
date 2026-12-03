#!/usr/bin/env bash
# Release gates in one command (R-042/R-032). Stops at the first failure.
set -euo pipefail
cd "$(dirname "$0")/.."

DRY_RUN="${1:-}"
run_gate() {
  local name="$1"; shift
  echo "== gate: $name"
  if [ "$DRY_RUN" != "--dry-run" ]; then
    "$@"
  fi
  echo "   ok"
}

run_gate adversarial  .venv/bin/python -m pytest tests/stress/test_adversarial_suite.py -q
run_gate poisoning    .venv/bin/python -m pytest tests/stress/test_cache_poisoning_gate.py -q
run_gate taxonomy     .venv/bin/python -m pytest tests/stress/test_taxonomy_sweep.py -q
run_gate intent       .venv/bin/python -m pytest tests/stress/test_intent_sweep.py -q
run_gate load         .venv/bin/python -m pytest tests/load -q
run_gate security     .venv/bin/python -m pytest tests/integration/test_tenant_isolation.py tests/integration/test_kms_encryption.py -q
run_gate lint         .venv/bin/ruff check .
echo "ALL RELEASE GATES PASSED"
