#!/usr/bin/env bash
# Create the three Bedrock guardrails GroundGate needs (R-006, R-012, output
# grounding). Ids are recorded in the environment, NEVER in the repo.
# Usage: bash scripts/create_guardrails.sh [--dry-run] [--region us-west-2]
set -euo pipefail

REGION="us-west-2"
DRY_RUN=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    --region) shift; REGION="${1:-us-west-2}" ;;
    --region=*) REGION="${arg#--region=}" ;;
  esac
done

create_guardrail() {
  local name="$1" description="$2"
  if [ "$DRY_RUN" = "1" ]; then
    echo "[dry-run] would create guardrail '${name}' in ${REGION}: ${description}"
    return 0
  fi
  aws bedrock create-guardrail --region "$REGION" \
    --name "$name" \
    --description "$description" \
    --blocked-input-messaging "GroundGate refusal" \
    --blocked-outputs-messaging "GroundGate refusal" \
    --query 'guardrailId' --output text
}

echo "== GroundGate guardrail creation (region: ${REGION}) =="
create_guardrail "groundgate-pii-egress" "outbound PII/secret detection for the egress gate"
create_guardrail "groundgate-prompt-attack" "PROMPT_ATTACK filter for the intent gate and inbound quarantine"
create_guardrail "groundgate-output-grounding" "contextual grounding check on model output"

if [ "$DRY_RUN" = "1" ]; then
  echo "[dry-run] PASS: three guardrails would be created; no AWS call made"
else
  echo "Record the printed ids in your environment (e.g. .env, never committed):"
  echo "  GUARDRAIL_PII_ID / GUARDRAIL_PROMPT_ATTACK_ID / GUARDRAIL_OUTPUT_GROUNDING_ID"
fi
