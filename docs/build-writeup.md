# GroundGate build write-up

## What was built
GroundGate is a governed web-search grounding broker on Amazon Bedrock AgentCore.
Callers invoke a single MCP tool, `ground`, through an AgentCore Gateway; the broker
applies a fixed pipeline of deterministic checks before and after the search call and
returns an evidence-only answer - claims bounded by citation URLs from the retrieved
evidence set, plus a synchronously signed receipt.

Code repository: this repository (`review/groundgate/repo`), CDK in `infra/`,
broker in `src/broker/`.

## The rule set and how each rule is enforced
1. **Evidence-only output contract** - the answer schema is server-owned and frozen
   (`additionalProperties: false`); one repair pass may drop claims but never add a
   citation. Every citation URL must be a member of the retrieved evidence set.
2. **PII never leaves raw** - the egress gate redacts (SAFE_SCRUB) or refuses
   (STRICT_BLOCK) before the provider is called. There is no re-hydration of
   scrubbed PII anywhere in the response path.
3. **Intent before egress** - the IntentPolicyGate evaluates four deterministic
   rules (budget bypass, PII exfil, contract break, cache poisoning) before any
   external call; first match wins with exactly one sub-reason.
4. **Domain allowlist/denylist** - forbidden domains are denied even when a caller
   also allows them (forbid wins).
5. **Rate and budget ceilings** - a zero-queue global token bucket holds the
   account under the 10 req/s ceiling; per-tenant hourly budget reservations are
   atomic conditional writes.
6. **Inbound quarantine** - every inbound snippet is guardrail-checked before
   admission; quarantined snippets reach neither cache tier; zero usable evidence
   is a 422 refusal with a signed receipt, never an empty answer.
7. **Cache isolation** - tenant tier is invisible across tenants; the shared tier
   carries no tenant column and no query text and is reachable only through the
   broker. Entries expire with extract, metadata and embedding deleted together.
8. **Signed receipts** - every answer carries a receipt signed synchronously with
   the asymmetric CMK; signing failure is a refusal, never an unsigned receipt.

## Architecture
AgentCore Gateway (MCP) -> broker Lambda -> the W1 pipeline of srd.md:
normalize, volatility classify, intent gate, egress gate, domain/budget/TTL policy,
two-tier cache lookup, global rate limiter, provider router (InvokeWebSearch),
inbound quarantine, trust-tiered cache write, contract validate+repair,
synchronous receipt signing. DynamoDB state stores, two environment CMKs,
CloudWatch/OTel telemetry.

## What did not work (honest log)
See `docs/broken-rules.md` - including the semantic-cache floor calibration still
pending live measurement, and the mock provider being unavailable outside the
gated environment by design, which limits offline demo realism.

## Post-plan conformance hardening (2026-12-03)

After the four milestones completed, a conformance review found seven wiring gaps
between the specs and the application. All seven are now fixed, each proven by a
failing-then-passing conformance test (`tests/conformance/`, 26 tests):

1. W1 ordering: cache lookup now precedes the rate limiter — cache hits no longer
   consume provider tokens. Two existing tests had encoded the buggy ordering and
   were corrected to spec.
2. The REST facade now maps `Refusal` to the taxonomy HTTP status instead of 500.
3. All 11 OpenAPI paths are mounted (previously 6) — machine-checked against the spec.
4. Cache-hit answers are normalized and validated against the frozen schema before serving.
5. Telemetry spans, cost events, degraded-mode marking, and fail-closed health payloads
   are wired into the request path.
6. Production selects the live provider chain; the mock exists only in gated environments.
7. The live provider adapter was rewritten against the real InvokeWebSearch service
   model after the first live run exposed guessed field names — see broken-rules entries 9-10.

The deployed dev stack now runs with `DEMO_MODE` removed: real web search through
the AWS-managed `web-search.v1` tool, evidenced in `docs/stress-suite.md`.

## Evidence artifacts

- `screenshots/demo-run.png` — browser capture of the real deployed run.
- `scripts/live_proof.py` — reproducible SigV4 proof against the deployed
  AgentCore Gateway: real search, citations, signed receipt, `tenant_exact`
  repeat and live refusal.
- `docs/stress-suite.md` — adversarial prompts, expected outcomes and observed
  behavior.

Narrated demonstration videos are attached to the hackathon submission rather
than stored in this source repository.
