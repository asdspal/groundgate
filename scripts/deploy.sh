#!/usr/bin/env bash
# Deploy the GroundGate walking skeleton to one environment (M0.8).
# Usage: bash scripts/deploy.sh [dev]
set -euo pipefail
cd "$(dirname "$0")/.."

ENVIRONMENT="${1:-dev}"
echo "[deploy] environment: ${ENVIRONMENT}"

if [ ! -x .venv/bin/python ]; then
  echo "[deploy] creating virtual environment"
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi

echo "[deploy] bundling the broker Lambda package"
rm -rf build/lambda_bundle
mkdir -p build/lambda_bundle
cp -r src fixtures build/lambda_bundle/
find build/lambda_bundle -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
# boto3/botocore are bundled because the Lambda runtime ships a version that
# predates bedrock-agentcore InvokeWebSearch (broken-rules entry 10).
.venv/bin/pip install -q -t build/lambda_bundle --only-binary=:all: jsonschema==4.26.0 boto3==1.44.18 botocore==1.44.18 2>/dev/null \
  || .venv/bin/pip install -q -t build/lambda_bundle jsonschema==4.26.0 boto3==1.44.18 botocore==1.44.18

echo "[deploy] synthesizing"
npx cdk synth --app '.venv/bin/python infra/app.py' --quiet --context environment="${ENVIRONMENT}"

echo "[deploy] deploying stack groundgate-${ENVIRONMENT}"
npx cdk deploy --app '.venv/bin/python infra/app.py' \
  --context environment="${ENVIRONMENT}" \
  --require-approval never \
  --outputs-file "build/groundgate-${ENVIRONMENT}-outputs.json" \
  "groundgate-${ENVIRONMENT}"

echo "[deploy] PASS: stack outputs written to build/groundgate-${ENVIRONMENT}-outputs.json"
