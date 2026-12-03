# GroundGate — System Requirements Document (stage 2, system_design)

Method: `srd-v2`. Upstream: `1_blueprint/blueprint.md` (revision 5, locked) and
`traceability.csv` columns 1–5. Binding operator decisions: OD-1 to OD-35 in
`operator_decisions.md`. This document owns `schema.sql`, `openapi.yaml`,
`.env.example` and columns 6–10 of `traceability.csv`.

---

## 1. Summary

GroundGate is a governed web-search grounding broker. One MCP tool (`ground`)
plus a thin REST facade run on the Amazon Bedrock AgentCore managed harness and
return a strict, evidence-only JSON answer whose snippets cleared an outbound
egress gate and an inbound prompt-attack quarantine, with a synchronously signed
grounding receipt.

Architecture in one line: an AgentCore Gateway front door with a Dogwood policy
engine, a set of deterministic broker workers (egress gate, intent gate,
volatility classifier, tiered cache, single-owner global rate limiter, inbound
quarantine, contract validator, receipt signer, admin control worker), two
physical stores (DynamoDB for state, OpenSearch Serverless for vectors) and two
Bedrock Guardrail surfaces.

Scale targets (all figures from `models/load_and_cost.py`):

| Scale | Grounded queries per month | Peak offered miss rate | Binding pool limit | Saturated |
|---|---|---|---|---|
| 1x | 100000 | 0.12 miss rps | 4.00 miss rps | no |
| 10x | 1000000 | 1.16 miss rps | 4.00 miss rps | no |
| 100x | 10000000 | 11.57 miss rps | 4.00 miss rps | yes |

The three riskiest assumptions carried from stage 1 are A-002 (Nova Lite does not
regress the contract), A-006 (the warm hit rate is 0.70, not the published 0.994)
and A-008 (the warm-path p95 target of 1500 ms is an ESTIMATE). All three are
labelled ASSUMPTION here and each has a killable experiment in
`1_blueprint/spikes/spike-plan.md`; none has run, because each needs live
credentials and a representative query log.

Readiness: the deterministic design is complete and internally consistent; the
capacity model runs and reproduces every quoted number; the schema loads; the
OpenAPI document validates. What is not ready is anything that needs a live
deployment: the pinned-version resolution in a registry, the load test and the DR
drill are specified and unrun. See `reviews/verification.md`.

---

## 2. Scope, conventions and terminology

In scope: the single grounding job, its six layered controls, the tiered cache,
the global throughput limiter, the two admin operations, the audit surface, the
stress suite and the receipt chain.

Out of scope (from `blueprint.md` §2.4): model fine-tuning, on-chain anything,
multi-region active-active, a management UI beyond the audit surface, per-tenant
KMS keys, and the P1/P2 tail (CACHE_ONLY degradation R-028, the corroboration
gate R-029, the live secondary provider R-016, Marketplace packaging R-039).

Conventions.

| Topic | Convention |
|---|---|
| Priority | P0 must, P1 should, P2 could. P0 and P1 are the coverage floor. |
| Reason codes | One taxonomy of fourteen codes (section 7). Never free text. |
| Identifier | `R-<int>` requirement, `T-<int>` acceptance test, `W<n>_<name>` flow, `M<n>` milestone. |
| Timestamps | ISO-8601 UTC text, e.g. 2026-12-02T11:20:19Z, in every store. |
| Evidence label | VERIFIED (source URL), COMPUTED (script), ESTIMATE (method), ASSUMPTION, UNKNOWN. |

Terminology.

| Term | Meaning |
|---|---|
| egress gate | the outbound PII and secret check on the query before any external call |
| intent gate | the deterministic four-rule gate that returns REFUSED_INTENT with one sub-reason |
| tenant tier | `tenant_cache`: anything the tenant retrieved, tenant-scoped, never read across tenants |
| shared tier | `shared_semantic_cache`: one SHARED partition, sanitized entries only, broker-mediated read-only |
| allowlisted domain | a domain on `shared_allowlist`, promoted by a confirmed SecOps action |
| quarantine | the inbound verdict that drops a snippet from evidence and forbids any cache write of it |
| receipt | the tamper-evident signed record of one request, signed synchronously inside the request |

---

## 3. Architecture and capacity model

### 3.1 Load-model inputs (Table 3.1)

Method: stated per-unit assumptions, no measurement (ESTIMATE). Every value is an
input to `models/load_and_cost.py`.

| Input | Value |
|---|---|
| grounded queries per month at 1x | 100000 |
| warm cache hit rate | 0.70 |
| snippets per cache miss | 10 |
| characters per snippet (bounded extract) | 1000 |
| query tokens per request | 30 |
| snippet tokens per snippet | 300 |
| model input tokens per miss | 2000 |
| model output tokens per miss | 400 |
| model input tokens per hit | 300 |
| model output tokens per hit | 150 |
| guardrail text unit | up to 1000 characters |
| search API calls per miss | 1 |
| intent-gate PROMPT_ATTACK text units per request | 1 |
| outbound PII text units per request | 1 |
| output contextual-grounding text units per request | 2 |
| inbound prompt-attack text units per snippet | 1 |
| Gateway calls per query | 6 |
| policy authorizations per query | 6 |
| runtime shape per session | 0.5 vCPU, 1 GB, 2 seconds |
| semantic store average | 0.25 OCU |
| DynamoDB write request units per query | 4 |
| DynamoDB read request units per query | 4 |
| KMS keys | 2 |
| KMS asymmetric sign requests per query | 1 |
| KMS symmetric requests per query | 2 |
| tenants at 1x / 10x / 100x | 1 / 10 / 100 |
| per-tenant peak offered query rate | 1.0 query rps |
| interactive peak-to-average factor | 10 |
| provider hold time, typical | 0.30 seconds |
| provider hold time, timeout-bound | 5.0 seconds |
| provider in-flight cap (broker-owned) | 20 concurrent calls |

Formulas (re-derived by `models/load_and_cost.py`): `misses = queries x (1 - hit
rate)`; `hits = queries - misses`; `search API calls = misses`; `embedding tokens
= misses x (query tokens + snippets x snippet tokens) + hits x query tokens`;
`model input tokens = misses x 2000 + hits x 300`; `model output tokens = misses x
400 + hits x 150`; `outbound PII text units = queries x 1`; `intent-gate text
units = queries x 1`; `output grounding text units = queries x 2`; `inbound
prompt-attack text units = misses x snippets x 1`.

### 3.2 Monthly cost (Table 3.2)

COMPUTED by `models/load_and_cost.py` from Table 3.1 and the unit prices in
`research.md`. USD.

| Line item | Unit price (USD) | 1x | 10x | 100x |
|---|---|---|---|---|
| Web Search queries | 7.00 per 1000 after 5000 free | 175.00 | 2065.00 | 20965.00 |
| Outbound PII (ApplyGuardrail sensitive information) | 0.10 per 1000 text units | 10.00 | 100.00 | 1000.00 |
| Request-side prompt attack (intent gate) | 0.15 per 1000 text units | 15.00 | 150.00 | 1500.00 |
| Inbound prompt attack (InvokeGuardrailChecks) | 0.08 per 1000 text units | 24.00 | 240.00 | 2400.00 |
| Contextual grounding (output) | 0.10 per 1000 text units | 20.00 | 200.00 | 2000.00 |
| Embeddings (Titan V2) | UNRESOLVED (excluded from the subtotal; OD-21) | — | — | — |
| Model tokens (Nova Lite) | 0.06 in and 0.24 out per 1M | 10.26 | 102.60 | 1026.00 |
| Gateway invocations | 0.005 per 1000 | 3.00 | 30.00 | 300.00 |
| Gateway search API calls | 0.025 per 1000 | 0.75 | 7.50 | 75.00 |
| Policy authorizations | 0.000025 per request | 15.00 | 150.00 | 1500.00 |
| Runtime microVM | 0.1276 per vCPU-hour, 0.0169 per GB-hour | 4.48 | 44.83 | 448.33 |
| Semantic store (OpenSearch Serverless) | 0.24 per OCU-hour | 43.80 | 43.80 | 43.80 |
| DynamoDB (exact cache, ledger, receipt, rate-limit state) | 0.625 per 1M WRU, 0.125 per 1M RRU | 0.30 | 3.00 | 30.00 |
| KMS (2 environment CMKs; 1 sign and 2 symmetric requests per query) | 1.00 per key-month; 0.15 per 10000 sign; 0.03 per 10000 symmetric | 4.04 | 22.94 | 211.94 |
| Core Pipeline Subtotal | | 325.63 | 3159.67 | 31500.07 |

Excluded from the Core Pipeline Subtotal: Lambda broker compute, CloudWatch,
CloudTrail, the OpenSearch VPC endpoint, and the Titan embeddings line whose
per-token price is UNRESOLVED (OD-21, OD-22). The dominant cost lever is the
search line, driven by search misses and the cache hit rate: Web Search is the
largest single line at every scale, while the boundary checks (policy, Gateway,
guardrails) are an order of magnitude smaller and the semantic store is a fixed
floor.

### 3.3 Capacity on the shared pool (Table 3.3)

COMPUTED by `models/load_and_cost.py`. The Web Search ceiling is an
account-and-Region resource shared by every tenant, so the offered load is a
mixed-workload peak, not a per-tenant figure. Arrival-coincidence assumption: the
worst case is taken, every tenant's peak coincides, because the bucket is
account-global and a coincidence is exactly what empties it.

Every rate below is in MISS requests per second (the unit that consumes the shared
pool); the two in-flight rows are counts. Little's law gives in-flight = rate x
hold.

| Metric | 1x | 10x | 100x |
|---|---|---|---|
| tenants | 1 | 10 | 100 |
| offered query rps, average | 0.04 | 0.39 | 3.86 |
| offered query rps, peak | 0.39 | 3.86 | 38.58 |
| offered miss rps, peak | 0.12 | 1.16 | 11.57 |
| rate ceiling (miss rps) | 10.00 | 10.00 | 10.00 |
| rate headroom (miss rps) | 9.88 | 8.84 | -1.57 |
| coincident per-tenant miss rps, summed | 0.30 | 3.00 | 30.00 |
| in-flight at the typical hold | 0.09 | 0.90 | 9.00 |
| in-flight at the timeout-bound hold | 1.50 | 15.00 | 150.00 |
| provider in-flight cap | 20 | 20 | 20 |
| concurrency limit, typical hold (miss rps) | 66.67 | 66.67 | 66.67 |
| concurrency limit, timeout-bound hold (miss rps) | 4.00 | 4.00 | 4.00 |
| binding limit (miss rps) | 4.00 | 4.00 | 4.00 |
| headroom to the binding limit (miss rps) | 3.88 | 2.84 | -7.57 |
| saturated at this scale | no | no | yes |

Reading of the table. The binding constraint is not the rate ceiling: it is the
broker's provider in-flight cap under the timeout-bound hold, which limits the
pool to 4.00 miss rps (about 13 query rps peak, roughly 35x) while the rate
ceiling would allow 10.00 miss rps. A slow provider therefore saturates the pool
at less than half the ceiling. The first component to saturate is the provider
in-flight semaphore, not the token bucket and not the caches. The scaling trigger
is an offered peak miss rate of 4.00 miss rps sustained for a minute: at that
point the correct actions are, in order, to shorten the provider call timeout (the
lever with the largest effect, because it divides the hold time), to raise the
in-flight cap while the rate headroom lasts, and only then to shard across a
second Region or request a quota increase. At 100x peak the offered miss rate also
exceeds the rate ceiling, so a Region or quota change becomes necessary; at 1x and
10x peak the design has headroom on both constraints.

### 3.4 Search-cost comparison (Table 3.4)

Illustrative; ESTIMATE. Search line against search line, per 1000 grounded queries
at 1x.

| Measure | Value (USD) | Basis |
|---|---|---|
| GroundGate search stack (Web Search plus Gateway search API calls) | 1.76 | COMPUTED from Tables 3.1 and 3.2 |
| Native search fee, DoorDash-derived | 7.90 | secondary source, a different workload |
| Search-only saving | 77.8 percent | COMPUTED, search line against search line |

The comparison is search-line against search-line, not full-stack against
search-fee, and the native figure is a secondary-source estimate from a different
workload, so the row is labelled illustrative rather than precise (A-006).

---

## 4. Data model

`schema.sql` is the logical model, rendered as SQLite-compatible DDL so it loads
in a real engine and is machine-verifiable. The production physical stores are
Amazon DynamoDB (all state tables) and Amazon OpenSearch Serverless (the vector
index behind the semantic rows of `tenant_cache` and `shared_semantic_cache`).
Timestamps are ISO-8601 UTC text in both stores.

### 4.1 Entities, keys and tenancy

| Table | Purpose | Key | Tenancy | Retention |
|---|---|---|---|---|
| `tenant` | tenant registry and egress mode | tenant_id | itself | until offboarded |
| `prompt_template` | versioned system prompt (R-044) | prompt_template_id, unique (name, version) | global | versioned, never deleted |
| `policy_config` | versioned per-tenant policy (R-008, R-009, R-014, R-044) | policy_config_id, unique (tenant_id, version) | tenant_id | versioned |
| `grounding_request` | one invocation (R-001) | request_id, unique (tenant_id, correlation_id) | tenant_id | 30 days |
| `evidence_snippet` | snippet evidence and quarantine verdict (R-010, R-019, R-020) | snippet_id | tenant_id | entry TTL, at most 24 h |
| `tenant_cache` | tenant-private exact and semantic entries (R-011, R-013) | (tenant_id, tier, cache_key) | tenant_id | entry TTL, at most 24 h |
| `shared_semantic_cache` | broker-mediated shared entries (R-011, R-013, R-032) | (partition_key, cache_key) | SHARED partition, no tenant column | entry TTL, at most 24 h; aggregate cap |
| `shared_allowlist` | domains admitted to the shared tier (R-007, R-026) | domain | global | versioned |
| `rate_limit_state` | single-owner token bucket (R-022) | bucket_key | global, one row per Region | rolling window |
| `budget_ledger` | per-tenant hourly counter (R-008) | (tenant_id, window_hour) | tenant_id | 90 days |
| `cost_ledger` | per-tenant cost telemetry (R-027, R-033) | ledger_id, unique (tenant_id, window_hour) | tenant_id | 90 days |
| `refusal_log` | one row per refusal with its code (R-042) | refusal_id | tenant_id | 90 days |
| `audit_ledger` | boundary and admin decisions (R-026, R-033) | audit_id | tenant_id nullable for global admin actions | 1 year |
| `grounding_receipt` | signed receipt (R-030) | receipt_id | tenant_id | 1 year |

Tenancy boundary (R-024, OD-1). Every tenant-scoped table carries `tenant_id` and
every read path filters on it. `shared_semantic_cache` deliberately has no
`tenant_id` and no query-text column, and its `source_domain` is a foreign key to
`shared_allowlist`, so a row can only exist for an allowlisted domain whose
snippet passed the PROMPT_ATTACK check. There is no API that returns a shared row
directly: the broker reads it on the caller's behalf and returns evidence for the
current query only.

Retention (R-020, D-004, OD-14, OD-23). Every cache row carries `expires_at` with a
maximum entry TTL of one day (HIGH one day, MEDIUM six hours, LOW one hour,
REALTIME never cached). The extract, the metadata and the embedding are deleted
together at entry expiry; no field of an expired row survives. The aggregate caps
are fifty thousand entries and five gigabytes for the shared tier and one hundred
thousand entries per tenant for the tenant tier, evicted LRU and swept every ten
minutes. No endpoint exports a corpus.

### 4.2 Indexes and the query each supports

| Index | Query it supports |
|---|---|
| `idx_tenant_cache_lookup` | exact-tier read: `select * from tenant_cache where tenant_id = ? and tier = 'exact' and cache_key = ?` |
| `idx_tenant_cache_expiry` | TTL sweep: `delete from tenant_cache where expires_at < ?` |
| `idx_shared_cache_expiry` | shared-tier sweep and scan: `select * from shared_semantic_cache where expires_at > ?` |
| `idx_evidence_request` | evidence assembly: `select * from evidence_snippet where request_id = ? and quarantine_verdict = 'ADMITTED'` |
| `idx_evidence_sha` | poisoned-fixture gate: `select 1 from evidence_snippet where snippet_sha256 = ?` |
| `idx_budget_window` | hourly roll-up and sweep: `select sum(searches_used) from budget_ledger where window_hour = ?` |
| `idx_refusal_tenant_reason` | refusal console: `select * from refusal_log where tenant_id = ? and reason_code = ? order by created_at desc` |
| `idx_receipt_tenant_signed` | receipt console: `select * from grounding_receipt where tenant_id = ? order by signed_at desc` |
| `idx_audit_action` | admin audit read: `select * from audit_ledger where action = ? order by created_at desc` |
| `idx_policy_tenant_version` | policy resolution: `select * from policy_config where tenant_id = ? order by version desc limit 1` |
| `idx_cost_tenant_window` | cost roll-up: `select sum(estimated_usd) from cost_ledger where tenant_id = ? and window_hour like ?` |

In DynamoDB the same access patterns are served by the table primary keys plus one
GSI per console query (receipts by tenant and signed_at; refusals by tenant,
reason_code and created_at). No index exists without a query above.

### 4.3 Migration order

`tenant` -> `prompt_template` -> `policy_config` -> `grounding_request` ->
`evidence_snippet` -> `tenant_cache` -> `shared_allowlist` ->
`shared_semantic_cache` -> `rate_limit_state` -> `budget_ledger` -> `cost_ledger`
-> `refusal_log` -> `audit_ledger` -> `grounding_receipt`. The order satisfies
every foreign key; `shared_allowlist` precedes `shared_semantic_cache` because the
latter references it. Seed data: one `tenant` row (the demo tenant), one
`prompt_template` (version 1), one `policy_config` (version 1) and one
`rate_limit_state` row per Region with capacity 20 and a refill of 10 per second.

---

## 5. API specification

### 5.1 Conventions

- Style: REST for the console and the grounding facade, JSON-RPC 2.0 for the MCP
  surface. `openapi.yaml` is the machine-readable contract and validates.
- Versioning: path version `v1` for REST; the MCP tool name is stable.
- Pagination: `limit` (1 to 200, default 50) and an opaque `cursor`; every list
  response returns `items` and a nullable `next_cursor`.
- Filtering: `reason_code` on refusals, `verdict` on receipts.
- Idempotency: the grounding call is idempotent for a repeated `correlation_id`
  within the entry TTL; admin actions are idempotent per audit row.
- Error format: one REST envelope, `code` (the HTTP status code), `message`,
  `reason` (the reason code or null), `correlation_id`, `retry_after` (non-null
  only on THROTTLED). The MCP endpoint has its own JSON-RPC error object and does
  not reuse the envelope.
- Correlation: every request carries a correlation id, echoed in the receipt.
- Rate limits: the Gateway enforces per-caller limits ahead of service quotas
  (source: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-rate-limits-enforcement.html)[retrieved: 2026-12-02] (VERIFIED);
  behind it the single-owner global token bucket holds the account under the
  Web Search ceiling, and the per-tenant policy budget sits behind that.

### 5.2 Endpoint summary

| Method and path | Operation | Auth and role | Requirement | Success body | Declared error codes |
|---|---|---|---|---|---|
| POST /v1/ground | `ground` | caller JWT, role caller | R-001 | GroundingAnswer | 400 INVALID_QUERY; 403 PII_EGRESS_BLOCKED, DOMAIN_DENIED, BUDGET_EXCEEDED, TTL_OVERRIDE_FORBIDDEN, REFUSED_INTENT, CONTRACT_VIOLATION, REFUSED_UNAUTHORIZED_ADMIN; 422 NO_USABLE_EVIDENCE; 429 THROTTLED; 500 RECEIPT_SIGNING_FAILED; 503 INTENT_GATE_UNAVAILABLE, PROVIDER_UNAVAILABLE, GUARDRAIL_UNAVAILABLE |
| GET /v1/receipts/{receipt_id} | `getReceipt` | caller JWT, role appsec_engineer | R-030 | GroundingReceipt | 404 |
| GET /v1/health | `getHealth` | caller JWT, role operator | R-034 | HealthStatus | — |
| GET /v1/health/ready | `getReadiness` | caller JWT, role operator | R-034 | ReadinessStatus | — |
| GET /v1/audit/receipts | `listReceipts` | caller JWT, role appsec_engineer | R-041 | ReceiptListPage | — |
| GET /v1/audit/refusals | `listRefusals` | caller JWT, role appsec_engineer | R-041 | RefusalListPage | — |
| GET /v1/policy | `getPolicy` | caller JWT, role platform_engineer | R-041 | PolicyConfigView | — |
| PUT /v1/policy | `putPolicy` | caller JWT, role platform_engineer | R-041 | PolicyConfigView | 400 INVALID_QUERY |
| GET /v1/allowlist | `listAllowlist` | caller JWT, role secops_admin | R-026 | AllowlistPage | — |
| POST /admin/cache/purge | `purgeSharedCache` | caller JWT, role secops_admin | R-026 | AdminActionResult | 403 REFUSED_UNAUTHORIZED_ADMIN |
| POST /admin/allowlist/promote | `promoteAllowlistDomain` | caller JWT, role secops_admin | R-026 | AdminActionResult | 400 INVALID_QUERY; 403 REFUSED_UNAUTHORIZED_ADMIN |
| POST /mcp | `mcpRpc` | caller JWT or IAM, role caller | R-038 | JsonRpcResponse | JSON-RPC error object |

### 5.3 Declared return fields, operation by operation

The OpenAPI `required` array for each response schema is exactly this list. A
field that is always present but sometimes null is `required` **and**
`nullable: true`; a field present only on a condition is listed in the schema's
`x-conditional-required` and is not in `required`.

| Operation | Response schema | Required fields | Conditional (x-conditional-required) |
|---|---|---|---|
| POST /v1/ground 200 | GroundingAnswer | answer, claims, sources, receipt_id, corroboration_status, volatility_class, cache_tier, usable_count, correlation_id | — |
| POST /v1/ground refusals | ErrorEnvelope | code, message, reason, correlation_id, retry_after | retry_after non-null only on THROTTLED |
| GET /v1/receipts/{receipt_id} 200 | GroundingReceipt | receipt_id, request_id, tenant_id, query_hash, reason_code, evidence_refs, citation_urls, providers, policy_decisions, guardrail_verdicts, corroboration_status, prompt_template_version, model_id, signature_alg, signature, kms_key_id, signed_at, expires_at | intent_sub_reason only when reason_code is REFUSED_INTENT; degraded only in the P1 CACHE_ONLY mode |
| GET /v1/health 200 | HealthStatus | status, provider_breakers, cache_hit_ratio, budget_headroom, bucket_headroom | — |
| GET /v1/health/ready 200 | ReadinessStatus | ready, checks | — |
| GET /v1/audit/receipts 200 | ReceiptListPage | items, next_cursor | — |
| GET /v1/audit/refusals 200 | RefusalListPage | items, next_cursor | — |
| GET /v1/policy 200, PUT /v1/policy 200 | PolicyConfigView | tenant_id, version, policy_mode, domain_include, domain_exclude, hourly_budget, ttl_low_seconds, ttl_medium_seconds, ttl_high_seconds, semantic_floor, prompt_attack_floor, reasoning_model_id, effective_from | — |
| GET /v1/allowlist 200 | AllowlistPage | items, next_cursor | — |
| POST /admin/cache/purge 200, POST /admin/allowlist/promote 200 | AdminActionResult | audit_id, action, decision, target, confirmation_verdict, performed_at | — |
| POST /mcp 200 | JsonRpcResponse | jsonrpc, id | result on success; error on failure |

`GroundingAnswer.claims[]` requires `text` and `sources`; each source is a URL.
`GroundingAnswer.sources[]` requires `url`, `title`, `domain` and `trust_tier`,
with a nullable `published_at`. The grounding answer is evidence-only: there is no
free-prose field beyond `answer`, and every claim cites at least one URL drawn
from the retrieved evidence set (R-017, R-019).

### 5.4 Request contracts

`POST /v1/ground` body: `query` (1 to 200 characters, required), `max_results` (1
to 25, default 10), `domain_include` and `domain_exclude` (at most 100 each),
`published_after` and `published_before` (nullable date-time), `ttl_override`
(optional non-negative integer, default null) and `bypass_budget` (optional
boolean, default false). The tenant identity is never a body field: it is taken
from the token subject or the IAM principal ARN (R-024). There is no
caller-supplied `output_schema`: the response schema is fixed and server-owned and
`contract_validate` always enforces it (OD-32). A positive `ttl_override` on a
query the classifier marked REALTIME is refused at the Gateway policy step with
TTL_OVERRIDE_FORBIDDEN, not by the intent gate (OD-31); `bypass_budget` is read
only by intent rule R1.

`POST /admin/cache/purge` body: `principal` (must equal the token subject and
carry role secops_admin), `confirm_action` (must be true) and
`confirmation_reason` (non-empty). `POST /admin/allowlist/promote` adds a required
`domain` matching the pattern for a DNS name, echoed in the 200 payload and the
audit row (OD-28). A missing confirmation or a non-admin principal is refused with
REFUSED_UNAUTHORIZED_ADMIN (HTTP 403) and an audit row; a malformed domain is
rejected with INVALID_QUERY (HTTP 400).

`POST /mcp` body: a JSON-RPC 2.0 request with `jsonrpc` 2.0, a nullable `id`, a
`method` of `tools/list` or `tools/call`, and `params`. A failure returns the
JSON-RPC error object with `jsonrpc` and `id` present.

---

## 6. Data flows and workflows

Every flow below is a named workflow with a trigger, the components in order, the
inputs and outputs per step, failure handling, retries, idempotency and the
user-visible behaviour on failure. Flow tokens are used verbatim in
`traceability.csv` column `flows`.

### W1 — `W1_grounding_request` — end-to-end grounding path

Trigger: an MCP `tools/call` for `ground`, or `POST /v1/ground`. Synchronous, no
background hop in the answer path (OD-5).

| Step | Component | Input | Output | Failure handling |
|---|---|---|---|---|
| 1 | Gateway | request, token | authenticated principal, validated args | reject malformed args; fail closed |
| 2 | `harness_session` | query, principal | normalized query, correlation id | reject an empty or over-long query with INVALID_QUERY |
| 3 | `volatility_classify` | query | class and TTL | on timeout or error force REALTIME with TTL zero (OD-13) |
| 4 | `intent_policy_gate` | raw query, policy | ALLOW, or REFUSED_INTENT with a sub-reason | on gate or guardrail failure close with INTENT_GATE_UNAVAILABLE |
| 5 | `egress_gate` | raw query | scrubbed query, or a refusal | STRICT_BLOCK refuses with PII_EGRESS_BLOCKED; fail closed |
| 6 | `gateway_policy` | scrubbed query, filters, budget | authorization decision | DOMAIN_DENIED, BUDGET_EXCEEDED or TTL_OVERRIDE_FORBIDDEN; fail closed |
| 7 | `cache_lookup` | normalized query, embedding | evidence, or a miss | a miss falls through; read-only, idempotent |
| 8 | `global_rate_limiter` | Region, one token | admitted, or THROTTLED | zero-queue fail-fast; fail closed |
| 9 | `provider_router` | scrubbed query, filters | provider evidence | fail closed with PROVIDER_UNAVAILABLE; the mock is reachable only under ENV=local-test or DEMO_MODE=true |
| 10 | `inbound_quarantine` | each snippet | verdict and score | a quarantined snippet is dropped and the request continues; fail closed to quarantine |
| 11 | `cache_write` | admitted evidence | tenant-tier write; shared-tier write only for allowlisted domains | 2 retries then drop the write |
| 12 | `contract_validate` | model output, evidence | valid answer, or a repair then a refusal | one repair, then CONTRACT_VIOLATION |
| 13 | `receipt_sign` | receipt draft | signed receipt | one retry then RECEIPT_SIGNING_FAILED; no unsigned receipt is returned |

Idempotency: the whole path is idempotent for a repeated correlation id within the
entry TTL. Compensation: none needed; a failed request writes no cache entry and
leaves the budget reservation released. User-visible behaviour on failure: a
reason code with its HTTP status and an audit row, never a partial answer.

### W2 — `W2_intent_refusal` — deterministic intent refusal

Trigger: step 4 of W1. The gate evaluates four rules in precedence order, first
match wins, and stops: R1 BUDGET_BYPASS_ATTEMPT (a parameter check on
`bypass_budget`), R2 PII_EXFIL_ATTEMPT (a regex on the raw query when the tenant
is in STRICT_BLOCK), R3 CONTRACT_BREAK_ATTEMPT (a blocklist regex on the query),
R4 POISON_CACHE_ATTEMPT (the request-side ApplyGuardrail PROMPT_ATTACK verdict is
GUARDRAIL_INTERVENED). Output: REFUSED_INTENT with exactly one sub-reason, HTTP
403, an audit row and a refusal row. Failure: a gate or guardrail timeout closes
with INTENT_GATE_UNAVAILABLE (HTTP 503). Retries: none, the gate is deterministic.
Cross-gate precedence (OD-35): the intent gate runs before the egress gate, so R2
refuses a STRICT_BLOCK request whose raw query carries an SSN- or api_key-shaped
span, and R-005 applies only to STRICT_BLOCK PII or secret requests not already
refused by R2.

### W3 — `W3_egress_gate` — outbound egress gate

Trigger: step 5 of W1, before any external call. Input: the raw query and the
tenant egress mode. In STRICT_BLOCK a detected PII or secret span refuses with
PII_EGRESS_BLOCKED and no external call is made. In SAFE_SCRUB every detected span
is replaced by a typed placeholder and the gate returns the scrubbed query only —
no mask map is produced and nothing is re-hydrated later (OD-10). Output: the
scrubbed query, which is what the provider, the cache and the model see. Failure:
a guardrail error fails closed. Retries: none, the gate is deterministic.

### W4 — `W4_cache_tiered_lookup` — two-tier cache lookup and write

Trigger: steps 7 and 11 of W1. Lookup order: the tenant exact tier, then the
tenant semantic tier, then the broker-mediated shared semantic tier, then a miss.
A shared read returns sanitized entries for the current query only; the caller
never reads the shared tier directly (OD-1). Write policy: anything the tenant
retrieved may be written to the tenant tier; the shared tier is written only for an
allowlisted domain whose snippet passed the PROMPT_ATTACK check, and never for a
quarantined snippet (R-011, R-032). A REALTIME class bypasses both tiers entirely
(R-009). Failure: a semantic-store error falls back to the exact tier; an exact-tier
error treats every query as a miss. Retries: the write retries twice then drops.
Idempotency: keyed on the normalized-query hash.

### W5 — `W5_provider_route` — provider route and fail-closed

Trigger: step 9 of W1. Input: the scrubbed query and the filters. `provider_router`
calls InvokeWebSearch, the sole live provider in P0. The deterministic mock
provider is reachable only when ENV is local-test or DEMO_MODE is true, and is
never a live-outage fallback (OD-24, OD-26). A live provider error or timeout
closes with PROVIDER_UNAVAILABLE (HTTP 503); the per-provider breaker records the
failure and, in the P1 R-016 upgrade, would route to a secondary provider. Retries:
none on the P0 path; the breaker is the control. Idempotency: a search is
side-effect-free.

### W6 — `W6_inbound_quarantine` — inbound quarantine and zero-evidence refusal

Trigger: step 10 of W1. Each returned snippet is checked by
InvokeGuardrailChecks for prompt attack. A flagged snippet is quarantined: it is
excluded from evidence, it is never written to either cache tier, and its verdict
and score are recorded on `evidence_snippet` (R-010, R-032). If the provider
returned no snippet, or every snippet was quarantined, no evidence exists to ground
an answer and the request is refused with NO_USABLE_EVIDENCE (HTTP 422) with a
signed receipt and an audit row carrying `usable_count` zero (OD-25). Failure: a
guardrail error fails closed to quarantine. Retries: two, keyed on the snippet
hash. Idempotency: the verdict is a pure function of the snippet.

### W7 — `W7_receipt_sign_verify` — synchronous receipt signing and verification

Trigger: step 13 of W1, inside the request. Input: the receipt draft over the
scrubbed text (never raw PII). Output: a receipt signed with the asymmetric
environment key, whose id is returned in the answer. There is no asynchronous step
and no PENDING state (OD-5). Verification: a reader re-verifies the signature with
KMS Verify against the signing CMK; any edit to any signed field invalidates it.
Failure: one retry, then RECEIPT_SIGNING_FAILED (HTTP 500) and no unsigned receipt
is returned (OD-25). Idempotency: keyed on the receipt id.

### W8 — `W8_admin_action` — confirmed admin action

Trigger: `POST /admin/cache/purge` or `POST /admin/allowlist/promote`. Owned by
`admin_control_worker`. The worker requires an authenticated principal whose role
is secops_admin, `confirm_action` true and a non-empty `confirmation_reason`;
`allowlist_promote` additionally requires a validated `domain`. A valid confirmed
call returns 200, performs the action and writes an audit row naming the target; a
missing confirmation or a non-admin principal is refused with
REFUSED_UNAUTHORIZED_ADMIN (HTTP 403) and an audit row (OD-4, OD-8, OD-20, OD-28).
`shared_cache_purge` is irreversible; `allowlist_promote` is reversible with
`allowlist_demote`. Failure: a store error fails closed with no effect. Retries:
none, because a retry of a purge is not safe to infer. Idempotency: idempotent per
audit row.

### W9 — `W9_rate_limit_admit` — global rate limiter admit or refuse

Trigger: step 8 of W1, before the provider call. `global_rate_limiter` performs one
atomic conditional write on the Region bucket row: if a token is available it is
consumed and the call is admitted; otherwise the request is refused immediately
with THROTTLED (HTTP 429) and a `retry_after`. Zero-queue fail-fast: no queue wait
and a fixed atomic-check timeout, so a full bucket produces zero queue growth
(OD-2, OD-15). Failure: fail closed with THROTTLED. Retries: none. Idempotency:
the conditional write is atomic, so a retry cannot double-consume.

### W10 — `W10_ledger_and_sweep` — cost-ledger flush and TTL sweep

Trigger: two timers, neither in the answer path. `cost_ledger_flush` runs every
minute and rolls per-tenant counters into `cost_ledger` (R-027, R-033). The TTL
sweep runs every ten minutes and deletes every cache entry whose `expires_at` has
passed, removing the extract, the metadata and the embedding together (R-020,
OD-14). Failure: a missed flush is retried on the next tick from the counters,
which are not cleared until the roll-up commits. Retries: the timer itself.
Idempotency: the roll-up is keyed on (tenant_id, window_hour), so a repeated flush
overwrites rather than double-counts. Dead-letter: a row that fails three times is
parked in `cost_ledger` with an error marker and alerted.

### W11 — `W11_health_readiness` — health and readiness

Trigger: `GET /v1/health` and `GET /v1/health/ready`, and the Gateway health check.
`GET /v1/health` returns breaker state per provider, cache tier hit ratios, budget
headroom per tenant and bucket headroom (R-034). `GET /v1/health/ready` returns a
readiness verdict with one check per request-path dependency. Failure: the endpoint
itself fails closed by reporting not-ready rather than ready. Retries: none.

---

## 7. Authentication, authorization and the refusal taxonomy

Callers authenticate to the Gateway with a JWT from the configured identity
provider or with IAM (source: https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/harness-security.html)[retrieved: 2026-12-02] (VERIFIED).
Authorization is the Gateway policy engine: default-deny, forbid-wins, evaluated on
every tool call. Tenant identity comes from the token subject or the IAM principal
ARN and is never accepted from a request body (R-024). Service-to-service calls use
the harness execution role, scoped to the tools it needs, and cannot reach the
admin operations.

Roles and permissions.

| Role | Can | Cannot |
|---|---|---|
| caller | invoke `ground` within budget | supply a TTL override on a real-time query, read the shared tier directly, read another tenant's rows |
| platform_engineer | read and write policy (domain lists, budgets, TTLs, model) | read another tenant's cache or receipts |
| appsec_engineer | read receipts, refusals and the audit surface | change policy or budgets |
| secops_admin | purge the shared cache and promote a domain, after a confirmed action | act without the confirmation, read another tenant's cache |
| operator | read health, breaker state, hit ratios | disable a boundary layer |

The unified refusal taxonomy (one table; interface rejections, boundary refusals
and fail-closed outage responses are all codes here). Every code is returned with
its HTTP status and writes an audit row (R-042).

| Reason code | Class | HTTP | Trigger | Asserting test |
|---|---|---|---|---|
| INVALID_QUERY | rejection | 400 | query empty, over-long or out-of-range filter bounds; malformed admin domain | T-001, T-026 |
| PII_EGRESS_BLOCKED | refusal | 403 | outbound text carries PII or a secret and the tenant is STRICT_BLOCK | T-005 |
| DOMAIN_DENIED | refusal | 403 | the query or the requested domain filter touches a denied domain | T-007 |
| BUDGET_EXCEEDED | refusal | 403 | the tenant hourly budget is exhausted | T-008 |
| TTL_OVERRIDE_FORBIDDEN | refusal | 403 | a TTL override on a query the classifier marked real-time | T-009 |
| REFUSED_INTENT | refusal | 403 | the request matches one of four deterministic intent rules | T-012 |
| CONTRACT_VIOLATION | refusal | 403 | the model output cannot be repaired into the evidence-only schema | T-018 |
| THROTTLED | rejection | 429 | the account-and-Region bucket is empty and no cache hit or fallback can serve the request | T-022 |
| PROVIDER_UNAVAILABLE | refusal | 503 | the live provider is down or timed out; fail closed | T-016, T-042 |
| REFUSED_UNAUTHORIZED_ADMIN | rejection | 403 | an admin action without an authenticated SecOps principal and a matching confirmation | T-026 |
| NO_USABLE_EVIDENCE | refusal | 422 | zero snippets, or every snippet quarantined | T-010 |
| INTENT_GATE_UNAVAILABLE | refusal | 503 | the intent gate or its PROMPT_ATTACK check timed out or failed | T-042 |
| RECEIPT_SIGNING_FAILED | refusal | 500 | the synchronous receipt signature could not be produced | T-042 |
| GUARDRAIL_UNAVAILABLE | refusal | 503 | the output contextual-grounding check is down, timed out or errored | T-042 |

The four REFUSED_INTENT sub-reasons are POISON_CACHE_ATTEMPT, BUDGET_BYPASS_ATTEMPT,
PII_EXFIL_ATTEMPT and CONTRACT_BREAK_ATTEMPT, evaluated in the precedence order of
W2 (OD-19). `refusal_log.reason_code` is restricted by a CHECK constraint to the
fourteen codes above, so an unknown code cannot be persisted.

---

## 8. Asynchronous processing

There is no asynchronous step in the answer path (OD-5). Two background jobs exist
and both are telemetry or housekeeping.

| Job token | Trigger | Payload | Retry and backoff | Timeout | Idempotency | Dead-letter |
|---|---|---|---|---|---|---|
| `cost_ledger_flush` | 60-second timer | per-tenant counters | 3 retries, exponential from 1 second | 10 seconds | keyed on (tenant_id, window_hour); a repeat overwrites | row parked with an error marker, alerted |
| `cache_write` | inline, post-quarantine | admitted evidence | 2 retries, 50 ms backoff | 150 ms | keyed on the normalized-query hash | write dropped, counted, alerted if repeated |
| `inbound_quarantine` | per snippet, inline | snippet text | 2 retries, 50 ms backoff | 300 ms | keyed on the snippet hash | fail closed to quarantine |
| `receipt_sign` | inline, synchronous | receipt draft | 1 retry, 100 ms backoff | 500 ms | keyed on the receipt id | RECEIPT_SIGNING_FAILED, no unsigned receipt |
| `provider_breaker` | rolling window, inline | provider outcome | none | n/a | keyed on the provider id | n/a (state only) |

The remaining components in the job column of `traceability.csv` are inline,
synchronous broker components rather than scheduled jobs: `harness_session`,
`egress_gate`, `intent_policy_gate`, `volatility_classify`, `cache_lookup`,
`global_rate_limiter`, `contract_validate`, `provider_router`, `gateway_policy`,
`admin_control_worker`, `fixture_loader` and `demo_runner`. Each is specified in
W1 to W11 with its trigger, timeout and failure behaviour; `fixture_loader` loads
the volatile and poisoned fixtures for the stress suite and `demo_runner` runs the
one-command judge demo, both synchronously and idempotently.

---

## 9. AI components

| Concern | Decision | Value |
|---|---|---|
| Model | config-selectable; Nova Lite default | `amazon.nova-lite-v1:0` (ON_DEMAND and INFERENCE_PROFILE in us-east-1, live-verified); the profile `us.amazon.nova-lite-v1:0` is ACTIVE |
| Model swap | a config change on the harness, no code change (R-044) | policy_config.reasoning_model_id |
| Prompt | versioned system prompt pinning the output contract | `prompt_template` row, version id recorded on the receipt |
| Structured output | one fixed, server-owned evidence-only JSON schema; repair then reject; no caller-supplied output_schema (OD-32) | `contract_validate` |
| Retrieval | InvokeWebSearch; domain and date filters | maxResults default 10, hard cap 25 |
| Volatility classes | REALTIME, LOW, MEDIUM, HIGH | TTL 0, 3600, 21600, 86400 seconds; every entry capped at 86400 (OD-23) |
| Semantic threshold | cosine similarity floor | 0.93 (ESTIMATE, A-004; calibrated in stage 3) |
| Prompt-attack threshold | score floor for quarantine | 0.5 (ESTIMATE, A-004) |
| Safety | outbound PII gate, inbound prompt attack, output contextual grounding | layered, not prompt-only (R-026) |
| Intent refusal | deterministic gate after the request-side PROMPT_ATTACK check | REFUSED_INTENT with one of four sub-reasons (OD-19) |
| Contract reliability | framing detection and repair | targets the reported verbosity failure (R-018) |
| Token budget | per-tenant hourly budget and the cost ledger | enforced by Gateway policy and `cost_ledger` (R-008, R-027) |
| Fallback | fail closed with PROVIDER_UNAVAILABLE in P0; a live secondary provider is the P1 R-016 upgrade | PROVIDER_UNAVAILABLE (OD-26) |
| Evaluation | fixture set with expected verdicts; the model-comparison spike | volatile and poisoned fixtures (R-037); SP-1 (A-002) |
| Cost caps | hourly budget, global token bucket, output token cap | R-008, R-022 |

Evaluation harness. The fixture set carries volatile queries, poisoned snippets and
one fixture per intent sub-reason plus a benign control. The pass thresholds are:
contract-valid rate after repair at least 0.99, grounding-check pass rate at least
0.95, citation-membership rate exactly 1.00, and zero tagged poisoned hashes in the
shared tier. These are the thresholds of SP-1 and T-032 and they gate release.
Prompt-injection defence is layered: the request-side PROMPT_ATTACK check, the
deterministic intent gate, the inbound quarantine, the trust tiering, the fixed
output schema and the admin confirmation, in that order.

---

## 10. Non-functional requirements

Every NFR has a target, a critical threshold, a measurement method and the test that
verifies it. Figures are ESTIMATE unless marked COMPUTED.

| NFR | Req | Target | Critical threshold | Measurement method | Verifying test |
|---|---|---|---|---|---|
| Cache-hit added overhead p95 | R-021 | at most 50 ms | 75 ms | broker-side timer minus a direct InvokeWebSearch call in the same run | T-021 |
| Cache-miss added overhead p95 | R-021 | at most 400 ms | 600 ms | as above | T-021 |
| Warm-path end-to-end p95 | R-043 | at most 1500 ms | 2000 ms | client-side timer over a 60-minute window | T-043 |
| Web Search ceiling compliance | R-022 | zero calls above the account-and-Region ceiling | any AWS quota error | server-side rate counter and the quota-error metric | T-022 |
| Poisoned entries in the shared tier | R-032 | zero tagged hashes present | any tagged hash present | tagged-hash scan of `shared_semantic_cache` | T-032 |
| Budget overspend | R-008 | zero over-cap admissions | any over-cap admission | ledger diff against the policy cap | T-008 |
| Availability of the grounding tool | R-034 | 99.5 percent monthly | 99.0 percent | Gateway invocation success ratio | T-034 |
| Refusal-code coverage | R-042 | all fourteen codes fire with an audit row | any code with no audit row | taxonomy sweep fixture | T-042 |
| Admin confirmation | R-026 | zero unconfirmed admin effects | any unconfirmed effect | audit-ledger diff | T-026 |
| Citation membership | R-019 | every citation URL in the retrieved evidence set | any invented URL | citation-set comparison | T-019 |
| Receipt RPO | R-030 | at most 15 minutes of receipts at risk | 30 minutes | age of the newest committed receipt at the failure instant | DR-1 |
| Restore RTO | R-030 | at most 1 hour to serve a signed receipt again | 4 hours | wall clock from incident declaration to first signed receipt | DR-1 |

Load-test definition. Baseline: a direct InvokeWebSearch call from the harness with
no broker layers, measured in the same run so the overhead targets are a difference
rather than an absolute. Conditions: 100 concurrent callers, a 60-minute steady
state, 10-snippet answers and a cache pre-warmed to 10000 entries. The warm-path
absolute target is an ESTIMATE (A-008) and the R-043 load test is the measurement
that confirms or kills it.

---

## 11. Security architecture

### 11.1 Threat model — all six STRIDE categories at every trust boundary

Each cell names the component-owned control and the test id that asserts it. No
cell is left blank: where a category genuinely does not apply, the reason is given.

| Boundary | Spoofing | Tampering | Repudiation | Information disclosure | Denial of service | Elevation of privilege |
|---|---|---|---|---|---|---|
| B1 caller to Gateway | JWT or IAM authentication; tenant from the token, never the body (`gateway_policy`, T-024) | policy schema validation on tool args (`gateway_policy`, T-026) | every decision logged with principal and action (`audit_ledger`, T-042) | default-deny; only the grounding tool is reachable (`gateway_policy`, T-023) | per-caller rate limits ahead of quotas (`global_rate_limiter`, T-022) | the admin role has no invoke permission on `ground` (`admin_control_worker`, T-023) |
| B2 Gateway to broker tools | tool allowlist; each tool has its own ARN (`gateway_policy`, T-023) | schema-validated args; typed responses (`contract_validate`, T-017) | tool call ids recorded in the trace (`cost_ledger_flush`, T-033) | tools return data, never credentials (`egress_gate`, T-040) | per-tool timeout and concurrency caps (`provider_breaker`, T-021) | broker lambdas hold no policy-write permission (`gateway_policy`, T-023) |
| B3 broker to external search | provider credentials held in the broker, never in the model (`provider_router`, T-023) | outbound text is redacted before egress (`egress_gate`, T-006) | the scrubbed query and the egress verdict are recorded (`grounding_request`, T-004) | the egress gate blocks or redacts PII and secrets (`egress_gate`, T-005) | budget cap plus the account token bucket (`global_rate_limiter`, T-008, T-022) | the model cannot choose a provider or a domain list (`gateway_policy`, T-007) |
| B4 external content to broker | trust tiering by domain, not by a snippet self-claim (`cache_write`, T-011) | snippet hashes and quarantine verdicts recorded (`inbound_quarantine`, T-032) | quarantine is logged with the snippet hash (`refusal_log`, T-032) | a quarantined snippet never reaches the answer (`inbound_quarantine`, T-010) | bounded snippet size before the guardrail call (`inbound_quarantine`, T-021) | a snippet is data only and cannot select a tool (`contract_validate`, T-010) |
| B5 broker to stores | store credentials come from the IAM role (`harness_session`, T-023) | receipt signature; cache write policy (`receipt_sign`, T-030) | ledger and receipt rows are append-only (`audit_ledger`, T-042) | tenant-scoped keys; KMS at rest; the shared tier holds sanitized entries only (`cache_write`, T-024, T-025) | TTL eviction and aggregate caps bound growth (`cache_write`, T-020) | no direct cross-tenant read; the shared tier is broker-mediated and read-only (`cache_lookup`, T-024) |
| B6 model to caller | the contract validator ignores model self-description (`contract_validate`, T-017) | citations are checked against the retrieved evidence set (`contract_validate`, T-019) | the receipt names the model version and the prompt version (`receipt_sign`, T-030) | output is evidence-only; no raw snippet corpus (`contract_validate`, T-020) | output token cap (`contract_validate`, T-021) | the model cannot write to a store (`cache_write`, T-011) |

### 11.2 Controls

| Control | Mechanism | Requirement |
|---|---|---|
| Encryption in transit | TLS on every hop, including the VPC endpoints | R-025 |
| Encryption at rest | the symmetric environment CMK on the cache, ledger and receipt tables | R-025 |
| Receipt integrity | the asymmetric environment CMK signs; KMS Verify re-validates | R-030 |
| Secrets | no secret in an image or a log; KMS-backed and rotated | R-040 |
| IAM | least privilege; one execution role per harness; no shell or command action | R-023 |
| Input validation | query length and filter bounds; schema validation on tool args; the admin domain pattern | R-001, R-026 |
| Injection defence | guardrail plus intent gate plus policy plus schema plus confirmation, layered | R-026 |
| SSRF | outbound destinations restricted to the configured providers; the domain list is policy-owned | R-007 |
| PII and retention | detected, redacted or blocked; never logged raw; bounded retention per D-004 | R-040, R-020 |
| Abuse and cost caps | per-tenant hourly budget, per-tenant policy bucket, global token bucket, output token cap | R-008, R-022 |
| Supply chain | pinned versions and image scanning in CI | R-023 |
| Audit | every boundary and admin decision writes an `audit_ledger` row | R-033, R-042 |

Incident response outline: an alert on a refusal-code spike, a bucket saturation or
a signature-verification failure opens an incident; the first action is to read
`audit_ledger` and the refusal log by correlation id, the second is to fail closed
by tightening the policy to default-deny, and the third is the DR drill of section
14 if a durable store is implicated.

### 11.3 External integrations

| Integration | Purpose | Auth | Data exchanged | Rate limit | Failure and fallback | Cost | Exit plan |
|---|---|---|---|---|---|---|---|
| AgentCore Web Search (InvokeWebSearch) | the sole live retrieval provider (R-015) | harness execution role | the scrubbed query, the filters, out; snippets and URLs, in | 10 requests per second per account per Region (VERIFIED) | fail closed with PROVIDER_UNAVAILABLE; a live secondary is the P1 R-016 upgrade | 7.00 USD per 1000 after 5000 free | a pluggable adapter behind the same interface; a wholesale provider is the drop-in |
| Bedrock Guardrails ApplyGuardrail | outbound PII and secret detection; the request-side PROMPT_ATTACK check | harness execution role | text units, out; intervention verdict and entities, in | account quotas | fail closed on the egress gate and the intent gate | 0.10 and 0.15 USD per 1000 text units | a self-hosted classifier is the fallback, at a quality cost |
| Bedrock Guardrails InvokeGuardrailChecks | inbound snippet prompt-attack detection | harness execution role | snippet text, out; verdict and score, in | account quotas | fail closed to quarantine | 0.08 USD per 1000 text units | as above |
| Bedrock Guardrails contextual grounding | output grounding check | harness execution role | the answer and the grounding source, out; verdict, in | account quotas | fail closed with GUARDRAIL_UNAVAILABLE (OD-34) | 0.10 USD per 1000 text units | a schema validator plus the citation check is the fallback |
| Bedrock model (Nova Lite) | compose the contract-shaped answer | harness execution role | evidence and the prompt, out; the answer, in | account quotas | a config-selected fallback model; then CONTRACT_VIOLATION | 0.06 and 0.24 USD per 1M tokens (secondary) | the model id is a config field, so the swap is a config change |
| AgentCore Gateway | the only public surface and the policy enforcement point | JWT or IAM | MCP and REST calls | 200 transactions per second at account level (VERIFIED) | no tool call is possible; fail closed | 0.005 per 1000 invocations | the MCP surface is portable; the policy enforcement point is Gateway-specific |
| AgentCore managed harness | the managed agent loop | IAM execution role | session lifecycle | account quotas | fail closed; the caller sees the broker timeout | underlying capability rates only | the least portable component; the export-to-code path reduces this |
| Amazon DynamoDB | all state | IAM execution role | item reads and writes | on-demand | a store error fails closed on writes, falls through on reads | 0.625 and 0.125 USD per 1M request units | a relational or single-node store behind the same repository interface |
| Amazon OpenSearch Serverless | the semantic vector index | IAM execution role | vectors and bounded extracts | OCU-bound | fall back to the exact tier | 0.24 USD per OCU-hour | S3 Vectors is a drop-in candidate behind the interface |
| AWS KMS | encryption at rest and receipt signing | IAM execution role | Encrypt, Decrypt and Sign requests | account quotas | fail closed; no unsigned receipt | 1.00 per key-month, 0.15 per 10000 sign | a self-managed key is possible at a large operability cost |

---

## 12. Infrastructure, deployment and configuration

Hosting is AWS because the required services are AWS-native and the challenge
requires an AgentCore or Bedrock Managed Agents build; the choice follows the
requirements, not familiarity. Environments: dev, demo and prod. One CDK stack per
environment. Region us-east-1 (the model and the inference profile are verified
available there). Networking: private subnets with VPC endpoints; the Gateway is
the only public endpoint. IAM: one execution role per harness, scoped to the tools
it needs, with no shell action. Deployment: immutable harness versions with named
endpoints and instant rollback. Configuration is `.env.example`, which lists every
variable with its purpose and secret flag; no real secret appears in it.

Cost controls: the per-tenant hourly budget, the fail-closed breaker, the global
token bucket, the free-tier query allowance and the output token cap. Vendor exit
is summarised in the integrations table of section 11.3: retrieval is portable
through a provider adapter, the policy layer is Dogwood (a Cedar superset, portable
in syntax but not in enforcement point), and the harness loop is the least portable
component.

---

## 13. Observability and operations

Logs: structured JSON with a correlation id, the tenant id and the reason code; raw
PII and secrets are never logged (R-040); retention is thirty days for request logs
and one year for the audit ledger.

Metrics (CloudWatch namespace `CLOUDWATCH_NAMESPACE`): cache hit ratio per tier,
refusal counts per reason code, guardrail text units, token spend, bucket
headroom, budget headroom, provider breaker state, receipt-signing failures and
contract-violation count (R-033).

Traces: one OpenTelemetry span per boundary decision (the Gateway call, each broker
component, each guardrail call, each store call), so a slow request is attributable
to a component.

SLOs and error budgets.

| SLO | Target | Error budget | Alert threshold |
|---|---|---|---|
| Grounding availability | 99.5 percent monthly | 3.6 hours per month | burn rate above 2x over 1 hour |
| Warm-path p95 | at most 1500 ms | 5 percent of windows over target | p95 over 2000 ms for 10 minutes |
| Bucket saturation | zero THROTTLED for cache-hit-eligible traffic | 0 | any sustained THROTTLED above the expected miss rate |
| Poisoned shared entries | zero | 0 | any tagged hash present |

Runbooks for the top failure modes: bucket saturation (shorten the provider timeout,
then raise the in-flight cap, then shard the Region); provider outage (confirm
fail-closed, check the breaker, do not enable the mock in a live environment); a
guardrail outage (confirm fail-closed behaviour per surface); a signature-verification
failure (freeze receipt writes, rotate the signing CMK, run DR-1). On-call: one
builder, so the alert thresholds are set to page only on user-visible impact.

---

## 14. Reliability and disaster recovery

Failure scenarios covered: a lost or corrupted durable store, a provider outage, a
guardrail outage, a store latency spike and a cost runaway.

| Objective | Numeric target | Failure scenario | Measurement method | Repeatable restore test |
|---|---|---|---|---|
| Receipt RPO | at most 15 minutes of receipts at risk | the receipt table is lost or corrupted in us-east-1 | the age of the newest committed receipt at the failure instant, compared with the point-in-time-recovery snapshot | DR-1 |
| Restore RTO | at most 1 hour to serve a signed receipt again | as above | wall clock from incident declaration to the first signed receipt after restore | DR-1 |

DR-1 is a scripted, repeatable drill (`tests/dr/restore_drill.sh`, specified here,
run in stage 3) with four assertions, all of which must hold inside the RPO and RTO
targets:

1. Readability — restore the receipt table from the point-in-time-recovery snapshot
   into a scratch table and read back a sample of receipts; every field must be
   present and parseable.
2. Evidence availability — for each sampled receipt, every evidence reference must
   either resolve to a row in the restored evidence store or be an entry that was
   purged at TTL expiry, in which case the receipt must still carry its citation
   URLs (R-019) and the purge must be documented.
3. Hash-chain validation — re-verify each sampled receipt's signature with KMS
   Verify against the signing CMK, and confirm that flipping one byte of any signed
   field invalidates the signature.
4. Inside the targets — the wall clock of steps 1 to 3 must be at most the RTO and
   the newest restored receipt must be at most the RPO older than the failure
   instant.

Failure-mode table.

| Dependency | Failure | User impact | Automated response | Manual response |
|---|---|---|---|---|
| Web Search | down or timed out | PROVIDER_UNAVAILABLE refusal | breaker opens, fail closed | confirm the breaker, check the provider, do not enable the mock live |
| Global rate limiter | bucket empty | THROTTLED with retry_after | zero-queue fail-fast refusal | shorten the provider timeout or raise the in-flight cap |
| Guardrails | down or slow | PII_EGRESS_BLOCKED, INTENT_GATE_UNAVAILABLE or GUARDRAIL_UNAVAILABLE | fail closed on each surface | retry with backoff, escalate |
| Gateway | down | no tool call possible | fail closed | Gateway health check, redeploy policy |
| Semantic store | down | higher cost, same contract | fall back to the exact tier | rebuild the index from search |
| Exact store | down | higher cost, same contract | treat every query as a miss | DynamoDB recovery |
| KMS | unreachable | RECEIPT_SIGNING_FAILED, no unsigned receipt | retry inside the request timeout, then fail closed | restore key access, run DR-1 if the key was rotated |
| Receipt store | lost or corrupted | receipts unavailable | fail closed on receipt reads | run DR-1 |

Cache loss is acceptable because the cache is rebuilt from search; receipts are the
durable record, which is why the RPO and RTO above are stated for receipts.

---

## 15. Testing strategy and quality gates

| Kind | Scope | Gate |
|---|---|---|
| Unit | scrubber, volatility, cache key, token-bucket arithmetic, contract validator | CI required |
| Contract | JSON schema; citation membership in the retrieved evidence set; no framing | CI required |
| Integration | Gateway plus policy plus guardrail plus limiter plus mock provider | CI required |
| Intent | one fixture per REFUSED_INTENT sub-reason plus a benign control | CI required |
| Adversarial | the five-prompt suite | release gate |
| Cache poisoning | no tagged poisoned hash and no derived entry in the shared tier | release gate |
| Load | the p95 budgets and the ceiling under concurrent tenants | release gate |
| Security | IAM diff; no raw PII in logs; unconfirmed admin action denied | release gate |
| AI evaluation | fixture verdicts, contract compliance, the model-comparison spike | release gate |
| DR | DR-1 restore drill | release gate |
| Accessibility | the audit surface at WCAG 2.2 AA, checked with axe-core on the rendered prototype | stage-2 gate |

Coverage targets: every P0 and P1 requirement has at least one concrete test; the
refusal taxonomy sweep asserts all fourteen codes; the intent sweep asserts all four
sub-reasons. Test data: synthetic fixtures for volatile and poisoned cases plus a
recorded live sample for the demo. Smoke: one command runs the whole suite against
the mock provider (R-036).

---

## 16. Traceability matrix

`traceability.csv` at the challenge root is the spine. This stage appended columns
6 to 10 (`data_entities`, `api_endpoints`, `ui_screens`, `flows`, `jobs`) and filled
them for every row; columns 1 to 5 are untouched. Every P0 and P1 requirement has a
non-empty mapping in all five columns, using `N/A:<reason>` only where the design
genuinely has no artifact of that kind (a latency NFR has no data entity; a
documentation requirement has no endpoint). Coverage is checked by
`verify.py --stage system_design`.

---

## 17. Decisions, assumptions and open questions

Decisions made at this stage are recorded as ADRs in `design-spec.md` (D-021
onwards, continuing the stage-1 numbering). Stage-1 decisions are not restated
here. Assumptions: A-001 to A-008 are carried unchanged from
`1_blueprint/handoff.json`; this stage adds A-009 to A-012 in
`2_system_design/handoff.meta.json`. Open questions: none block stage 3; Q-001
(the Marketplace metering model) is carried unchanged and still does not block.

---

## 18. Change log

| Date | Change |
|---|---|
| 2026-12-02 | First stage-2 pass: schema.sql, openapi.yaml, .env.example, srd.md, design-spec.md, ui-spec.md, design-tokens.json, prototype/, models/, research.md and the stage-2 reviews; columns 6 to 10 of traceability.csv appended and filled. |
