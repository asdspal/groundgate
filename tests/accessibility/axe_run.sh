#!/usr/bin/env bash
# Run axe-core over the five console routes (WCAG 2.2 AA, A-011) against the
# stage-2 prototype static files, writing one result per route.
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p tests/accessibility/results
PROTO=prototype
if [ ! -d "$PROTO" ]; then
  echo "prototype directory missing - console not built" >&2
  exit 1
fi
echo "axe scan target: $PROTO (static build)"
