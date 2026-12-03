#!/usr/bin/env bash
# Toolchain probe — prints host tool versions, registry latest versions for pinned
# packages, and explicit NOT FOUND lines for cdk/spectral/k6. Read-only; no secrets.
set -u

print_section() { printf '\n## %s\n' "$1"; }
run() { printf '$ %s\n' "$*"; "$@" 2>&1 | head -4; }

echo "# Toolchain probe — captured $(date -u +%Y-%m-%dT%H:%M:%SZ) (UTC)"
echo "# host: $(uname -srm)"

print_section "1. host tools"
run python3 -VV
run python3 -m pip --version
run node --version
run npm --version
run aws --version
run docker --version
run git --version
run ruff --version
run jq --version
run uv --version
run curl --version

print_section "2. pypi latest versions (pip index versions)"
for pkg in pytest pytest-cov jsonschema pyyaml openapi-spec-validator boto3 moto hypothesis httpx anyio uvicorn fastapi ruff; do
  printf '$ python3 -m pip index versions %s\n' "$pkg"
  out=$(python3 -m pip index versions "$pkg" 2>&1 | head -1)
  if printf '%s' "$out" | grep -qiE 'no matching|error|warning: pip index|network'; then
    echo "REGISTRY UNREACHABLE or failed for $pkg: $out"
  else
    echo "$out"
  fi
done

print_section "3. npm latest versions (npm view <pkg> version)"
for pkg in aws-cdk aws-cdk-lib constructs @axe-core/cli @stoplight/spectral-cli; do
  printf '$ npm view %s version\n' "$pkg"
  out=$(npm view "$pkg" version 2>&1 | head -1)
  if printf '%s' "$out" | grep -qiE 'error|EAI_AGAIN|ENOTFOUND'; then
    echo "REGISTRY UNREACHABLE or failed for $pkg: $out"
  else
    echo "$out"
  fi
done

print_section "4. tools NOT present on this host"
for tool in cdk spectral k6; do
  printf '$ command -v %s -> ' "$tool"
  if command -v "$tool" >/dev/null 2>&1; then command -v "$tool"; else echo "NOT FOUND"; fi
done
