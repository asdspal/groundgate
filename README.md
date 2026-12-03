# GroundGate

GroundGate is a governed web-search grounding broker built on Amazon Bedrock AgentCore. It exposes one MCP tool, `ground`, that lets an agent search the live web while deterministic controls enforce what may leave, what may enter, what may be returned, and what must be recorded.

The core output contract is evidence-only: every claim must be supported by citations drawn from the retrieved evidence set, and every answer or refusal receives a signed receipt.

## Demo videos

- [Live deployed demo](https://youtu.be/ECbgFiuGkxE) — real web search, citations, signed receipts, cache behavior, and a live refusal.
- [Motion pitch and roadmap](https://youtu.be/qVVsdat8_jc) — problem, enforcement path, proof, prototype boundaries, and Marketplace roadmap.

## What it demonstrates

- Real AWS web search through the AWS-managed `web-search.v1` tool.
- Deterministic PII, intent, domain, budget, rate-limit, TTL, and cache controls.
- Inbound quarantine before retrieved content can enter cache or answers.
- Citation-membership and schema validation before responses are returned.
- KMS-signed receipts for answers and refusals.
- Tenant-aware cache behavior with exact-cache hits reported by the deployed broker.
- Adversarial tests covering prompt injection, budget bypass, PII exfiltration, contract abuse, and cache poisoning.
- Conformance tests that machine-check implementation behavior against the written specification.

## Repository layout

- `src/broker/` — governed request pipeline and MCP/REST adapters.
- `src/providers/` — live AWS provider, secondary provider, and gated mock provider.
- `src/contract/` — frozen evidence-only answer schemas and validators.
- `infra/` — AWS CDK deployment for the broker, Gateway, state, KMS, and IAM.
- `specs/` — system requirements, OpenAPI contract, and state schema.
- `prototype/` — static operator-console prototype.
- `docs/` — architecture, rules, stress suite, deployment notes, and honest broken-rules log.
- `scripts/live_proof.py` — SigV4 live proof against a deployed Gateway.
- `tests/` — unit, integration, contract, stress, security, conformance, and release-gate tests.

## Verification

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
npm install
./scripts/release_check.sh
```

For a faster scoped test run:

```bash
python3 -m pytest tests/unit tests/integration tests/conformance tests/contract tests/stress tests/security tests/docs -q
```

Some integration tests use local test doubles or skip when optional local services such as DynamoDB Local are unavailable.

## Deployment

See `docs/deployment.md`. The development deployment uses AWS CDK and an AgentCore Gateway protected by AWS IAM/SigV4. `scripts/live_proof.py` is the reproducible proof path for a deployed environment.

## Current prototype boundaries

Live today: AgentCore Gateway invocation, real web search, deterministic governance, evidence-only schema validation, warm-container exact caching, signed receipts, and live refusals.

Still prototype or roadmap scope: durable multi-table state in the deployed request path, managed Bedrock Guardrails, Titan/OpenSearch semantic caching, exported telemetry, verified end-user tenant identity, and the backend-connected operator console.

The detailed honest log is in `docs/broken-rules.md`.
