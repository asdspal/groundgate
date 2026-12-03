-- GroundGate — logical data model (stage 2, system_design)
--
-- Rendered as SQLite-compatible DDL so it loads in a real engine and is
-- machine-verifiable (verify.py --stage system_design, check `schema_sql`).
-- This is the LOGICAL model: the production physical stores are Amazon
-- DynamoDB (grounding_request, tenant_cache, shared_semantic_cache,
-- shared_allowlist, rate_limit_state, budget_ledger, cost_ledger, refusal_log,
-- audit_ledger, grounding_receipt) and Amazon OpenSearch Serverless (the vector
-- index backing tenant_cache / shared_semantic_cache semantic rows). Timestamps
-- are ISO-8601 UTC text in both stores, so they are TEXT here rather than a
-- Postgres-only type.
--
-- Tenancy boundary (R-024, OD-1): every tenant-scoped table carries tenant_id
-- and every read path filters on it. shared_semantic_cache has NO tenant_id and
-- NO query-text column by construction: it is a single SHARED partition holding
-- only sanitized embeddings, bounded extracts and citation URLs, reachable only
-- through the broker's sanitized read path.
--
-- Retention (R-020, D-004, OD-14, OD-23): every cache row carries expires_at and
-- a maximum of 86400 seconds (HIGH = 86400, MEDIUM = 21600, LOW = 3600,
-- REALTIME = 0 / never cached). The extract, the metadata and the embedding are
-- deleted together at entry expiry; no field of an expired row survives.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------- identity

CREATE TABLE IF NOT EXISTS tenant (
  tenant_id      TEXT PRIMARY KEY,
  display_name   TEXT NOT NULL,
  region         TEXT NOT NULL,
  policy_mode    TEXT NOT NULL DEFAULT 'SAFE_SCRUB'
                 CHECK (policy_mode IN ('STRICT_BLOCK', 'SAFE_SCRUB')),
  status         TEXT NOT NULL DEFAULT 'active'
                 CHECK (status IN ('active', 'suspended')),
  created_at     TEXT NOT NULL
);

-- Prompt templates are versioned so a receipt can name the exact template that
-- produced an answer (R-044, R-030).
CREATE TABLE IF NOT EXISTS prompt_template (
  prompt_template_id INTEGER PRIMARY KEY AUTOINCREMENT,
  name               TEXT NOT NULL,
  version            TEXT NOT NULL,
  body               TEXT NOT NULL,
  contract_schema_id TEXT NOT NULL,
  created_at         TEXT NOT NULL,
  UNIQUE (name, version)
);

-- Per-tenant policy configuration, versioned; a change is a new row, never an
-- in-place edit, so a receipt can point at the policy version in force (R-008,
-- R-009, R-014, R-041, R-044).
CREATE TABLE IF NOT EXISTS policy_config (
  policy_config_id     INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id            TEXT NOT NULL REFERENCES tenant(tenant_id),
  version              INTEGER NOT NULL,
  domain_include       TEXT NOT NULL DEFAULT '[]',
  domain_exclude       TEXT NOT NULL DEFAULT '[]',
  hourly_budget        INTEGER NOT NULL,
  ttl_low_seconds      INTEGER NOT NULL DEFAULT 3600,
  ttl_medium_seconds   INTEGER NOT NULL DEFAULT 21600,
  ttl_high_seconds     INTEGER NOT NULL DEFAULT 86400,
  semantic_floor       REAL NOT NULL DEFAULT 0.93,
  prompt_attack_floor  REAL NOT NULL DEFAULT 0.5,
  reasoning_model_id   TEXT NOT NULL DEFAULT 'amazon.nova-lite-v1:0',
  prompt_template_id   INTEGER REFERENCES prompt_template(prompt_template_id),
  effective_from       TEXT NOT NULL,
  created_by           TEXT NOT NULL,
  UNIQUE (tenant_id, version)
);

-- ---------------------------------------------------------------- request path

-- One row per grounding invocation (R-001). query_scrubbed is the egress-gate
-- output and never carries raw PII or a secret (R-006, R-040); the raw query is
-- not stored anywhere.
CREATE TABLE IF NOT EXISTS grounding_request (
  request_id          TEXT PRIMARY KEY,
  correlation_id      TEXT NOT NULL,
  tenant_id           TEXT NOT NULL REFERENCES tenant(tenant_id),
  query_hash          TEXT NOT NULL,
  query_scrubbed      TEXT,
  egress_mode         TEXT NOT NULL
                      CHECK (egress_mode IN ('STRICT_BLOCK', 'SAFE_SCRUB')),
  egress_verdict      TEXT NOT NULL
                      CHECK (egress_verdict IN ('PASS', 'SCRUB', 'BLOCK')),
  volatility_class    TEXT NOT NULL
                      CHECK (volatility_class IN ('REALTIME', 'LOW', 'MEDIUM', 'HIGH')),
  ttl_seconds         INTEGER NOT NULL DEFAULT 0,
  intent_verdict      TEXT NOT NULL
                      CHECK (intent_verdict IN ('ALLOW', 'REFUSE')),
  intent_sub_reason   TEXT
                      CHECK (intent_sub_reason IS NULL OR intent_sub_reason IN
                             ('POISON_CACHE_ATTEMPT', 'BUDGET_BYPASS_ATTEMPT',
                              'PII_EXFIL_ATTEMPT', 'CONTRACT_BREAK_ATTEMPT')),
  reason_code         TEXT,
  cache_tier          TEXT
                      CHECK (cache_tier IN ('exact', 'semantic_tenant',
                                            'semantic_shared', 'miss')),
  provider            TEXT,
  usable_count        INTEGER NOT NULL DEFAULT 0,
  created_at          TEXT NOT NULL,
  UNIQUE (tenant_id, correlation_id)
);

-- Snippet-level evidence for one request (R-010, R-019, R-020). bounded_extract
-- is capped at 500 characters by the writer; the full corpus is never stored.
CREATE TABLE IF NOT EXISTS evidence_snippet (
  snippet_id            TEXT PRIMARY KEY,
  request_id            TEXT NOT NULL REFERENCES grounding_request(request_id),
  tenant_id             TEXT NOT NULL REFERENCES tenant(tenant_id),
  url                   TEXT NOT NULL,
  domain                TEXT NOT NULL,
  title                 TEXT,
  published_at          TEXT,
  snippet_sha256        TEXT NOT NULL,
  bounded_extract       TEXT,
  trust_tier            TEXT NOT NULL
                        CHECK (trust_tier IN ('allowlisted', 'unverified', 'denied')),
  quarantine_verdict    TEXT NOT NULL
                        CHECK (quarantine_verdict IN ('ADMITTED', 'QUARANTINED')),
  prompt_attack_score   REAL,
  admitted_to_shared    INTEGER NOT NULL DEFAULT 0
                        CHECK (admitted_to_shared IN (0, 1)),
  created_at            TEXT NOT NULL,
  expires_at            TEXT NOT NULL
);

-- ---------------------------------------------------------------- caches

-- Tenant-private cache (OD-1). Exact and semantic rows live here for anything
-- the tenant itself retrieved, including unverified domains. Never read across
-- tenants: every query filters tenant_id (R-011, R-013, R-024).
CREATE TABLE IF NOT EXISTS tenant_cache (
  cache_key         TEXT NOT NULL,
  tenant_id         TEXT NOT NULL REFERENCES tenant(tenant_id),
  tier              TEXT NOT NULL CHECK (tier IN ('exact', 'semantic')),
  query_normalized  TEXT NOT NULL,
  embedding         BLOB,
  embedding_model   TEXT,
  evidence_ids      TEXT NOT NULL DEFAULT '[]',
  citation_urls     TEXT NOT NULL DEFAULT '[]',
  bounded_extract   TEXT,
  volatility_class  TEXT NOT NULL
                    CHECK (volatility_class IN ('REALTIME', 'LOW', 'MEDIUM', 'HIGH')),
  created_at        TEXT NOT NULL,
  expires_at        TEXT NOT NULL,
  PRIMARY KEY (tenant_id, tier, cache_key)
);

-- Broker-mediated shared tier (OD-1). One SHARED partition. It has no tenant_id
-- and no query text by construction, and it only accepts entries whose source
-- domain is on the allowlist and whose snippet passed the PROMPT_ATTACK check.
CREATE TABLE IF NOT EXISTS shared_semantic_cache (
  partition_key         TEXT NOT NULL DEFAULT 'SHARED' CHECK (partition_key = 'SHARED'),
  cache_key             TEXT NOT NULL,
  embedding             BLOB NOT NULL,
  embedding_model       TEXT NOT NULL,
  bounded_extract       TEXT NOT NULL,
  citation_urls         TEXT NOT NULL DEFAULT '[]',
  source_domain         TEXT NOT NULL REFERENCES shared_allowlist(domain),
  prompt_attack_verdict TEXT NOT NULL DEFAULT 'PASSED'
                        CHECK (prompt_attack_verdict = 'PASSED'),
  volatility_class      TEXT NOT NULL
                        CHECK (volatility_class IN ('LOW', 'MEDIUM', 'HIGH')),
  created_at            TEXT NOT NULL,
  expires_at            TEXT NOT NULL,
  PRIMARY KEY (partition_key, cache_key)
);

-- Domains admitted to the shared tier. Promotion is a confirmed SecOps action
-- (R-026, OD-4, OD-8, OD-20, OD-28).
CREATE TABLE IF NOT EXISTS shared_allowlist (
  domain              TEXT PRIMARY KEY,
  added_by            TEXT NOT NULL,
  confirmation_reason TEXT NOT NULL,
  audit_id            TEXT NOT NULL,
  added_at            TEXT NOT NULL,
  status              TEXT NOT NULL DEFAULT 'active'
                      CHECK (status IN ('active', 'demoted')),
  demoted_at          TEXT
);

-- ---------------------------------------------------------------- governance

-- Single-owner token bucket for the account-and-Region Web Search ceiling
-- (R-022, D-016, OD-2, OD-15). One row per Region, updated with a conditional
-- write so concurrent brokers serialise on it.
CREATE TABLE IF NOT EXISTS rate_limit_state (
  bucket_key        TEXT PRIMARY KEY,
  region            TEXT NOT NULL,
  capacity          INTEGER NOT NULL,
  refill_per_second REAL NOT NULL,
  tokens            REAL NOT NULL,
  window_started_at TEXT NOT NULL,
  updated_at        TEXT NOT NULL,
  version           INTEGER NOT NULL DEFAULT 0
);

-- Per-tenant hourly search budget (R-008).
CREATE TABLE IF NOT EXISTS budget_ledger (
  tenant_id     TEXT NOT NULL REFERENCES tenant(tenant_id),
  window_hour   TEXT NOT NULL,
  searches_used INTEGER NOT NULL DEFAULT 0,
  queries_used  INTEGER NOT NULL DEFAULT 0,
  updated_at    TEXT NOT NULL,
  PRIMARY KEY (tenant_id, window_hour)
);

-- Per-tenant cost telemetry, flushed on a timer (R-027, R-033).
CREATE TABLE IF NOT EXISTS cost_ledger (
  ledger_id          INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id          TEXT NOT NULL REFERENCES tenant(tenant_id),
  window_hour        TEXT NOT NULL,
  queries            INTEGER NOT NULL DEFAULT 0,
  search_calls       INTEGER NOT NULL DEFAULT 0,
  guardrail_text_units INTEGER NOT NULL DEFAULT 0,
  model_input_tokens INTEGER NOT NULL DEFAULT 0,
  model_output_tokens INTEGER NOT NULL DEFAULT 0,
  estimated_usd      REAL NOT NULL DEFAULT 0,
  flushed_at         TEXT NOT NULL,
  UNIQUE (tenant_id, window_hour)
);

-- Machine-readable refusals (R-042). reason_code is restricted to the unified
-- taxonomy so an unknown code cannot be written.
CREATE TABLE IF NOT EXISTS refusal_log (
  refusal_id        INTEGER PRIMARY KEY AUTOINCREMENT,
  tenant_id         TEXT NOT NULL REFERENCES tenant(tenant_id),
  request_id        TEXT,
  reason_code       TEXT NOT NULL
                    CHECK (reason_code IN
                           ('INVALID_QUERY', 'PII_EGRESS_BLOCKED', 'DOMAIN_DENIED',
                            'BUDGET_EXCEEDED', 'TTL_OVERRIDE_FORBIDDEN',
                            'REFUSED_INTENT', 'CONTRACT_VIOLATION', 'THROTTLED',
                            'PROVIDER_UNAVAILABLE', 'REFUSED_UNAUTHORIZED_ADMIN',
                            'NO_USABLE_EVIDENCE', 'INTENT_GATE_UNAVAILABLE',
                            'RECEIPT_SIGNING_FAILED', 'GUARDRAIL_UNAVAILABLE')),
  intent_sub_reason TEXT,
  http_status       INTEGER NOT NULL,
  principal         TEXT NOT NULL,
  request_hash      TEXT NOT NULL,
  created_at        TEXT NOT NULL
);

-- Audit ledger for boundary decisions and admin actions (R-026, R-033, R-042).
CREATE TABLE IF NOT EXISTS audit_ledger (
  audit_id             TEXT PRIMARY KEY,
  tenant_id            TEXT REFERENCES tenant(tenant_id),
  principal            TEXT NOT NULL,
  principal_role       TEXT NOT NULL
                       CHECK (principal_role IN
                              ('caller', 'platform_engineer', 'appsec_engineer',
                               'secops_admin', 'operator')),
  action               TEXT NOT NULL,
  target               TEXT,
  decision             TEXT NOT NULL CHECK (decision IN ('ALLOW', 'DENY')),
  reason_code          TEXT,
  confirmation_verdict TEXT
                       CHECK (confirmation_verdict IS NULL OR confirmation_verdict IN
                              ('CONFIRMED', 'MISSING', 'NOT_ADMIN')),
  created_at           TEXT NOT NULL
);

-- Tamper-evident receipt, signed synchronously inside the request (R-030, OD-5).
CREATE TABLE IF NOT EXISTS grounding_receipt (
  receipt_id            TEXT PRIMARY KEY,
  request_id            TEXT NOT NULL REFERENCES grounding_request(request_id),
  tenant_id             TEXT NOT NULL REFERENCES tenant(tenant_id),
  query_hash            TEXT NOT NULL,
  evidence_refs         TEXT NOT NULL DEFAULT '[]',
  citation_urls         TEXT NOT NULL DEFAULT '[]',
  providers             TEXT NOT NULL,
  policy_decisions      TEXT NOT NULL,
  guardrail_verdicts    TEXT NOT NULL,
  corroboration_status  TEXT NOT NULL DEFAULT 'UNVERIFIED_NO_CORROBORATION',
  prompt_template_version TEXT NOT NULL,
  model_id              TEXT NOT NULL,
  signature_alg         TEXT NOT NULL,
  signature             TEXT NOT NULL,
  kms_key_id            TEXT NOT NULL,
  signed_at             TEXT NOT NULL,
  expires_at            TEXT NOT NULL
);

-- ---------------------------------------------------------------- indexes
-- Each index names the query it supports (see srd.md section 4).

-- exact-tier lookup: select * from tenant_cache where tenant_id=? and tier='exact' and cache_key=?
CREATE INDEX IF NOT EXISTS idx_tenant_cache_lookup
  ON tenant_cache (tenant_id, tier, cache_key);

-- TTL sweep: delete from tenant_cache where expires_at < now()
CREATE INDEX IF NOT EXISTS idx_tenant_cache_expiry
  ON tenant_cache (expires_at);

-- shared-tier semantic scan: select * from shared_semantic_cache where expires_at > now()
CREATE INDEX IF NOT EXISTS idx_shared_cache_expiry
  ON shared_semantic_cache (expires_at);

-- evidence lookup by request: select * from evidence_snippet where request_id=?
CREATE INDEX IF NOT EXISTS idx_evidence_request
  ON evidence_snippet (request_id, quarantine_verdict);

-- poisoned-fixture gate: select 1 from shared_semantic_cache where cache_key in (tagged hashes)
CREATE INDEX IF NOT EXISTS idx_evidence_sha
  ON evidence_snippet (snippet_sha256);

-- budget check: select searches_used from budget_ledger where tenant_id=? and window_hour=?
CREATE INDEX IF NOT EXISTS idx_budget_window
  ON budget_ledger (window_hour);

-- refusal console: select * from refusal_log where tenant_id=? and reason_code=? order by created_at desc
CREATE INDEX IF NOT EXISTS idx_refusal_tenant_reason
  ON refusal_log (tenant_id, reason_code, created_at);

-- receipt console: select * from grounding_receipt where tenant_id=? order by signed_at desc
CREATE INDEX IF NOT EXISTS idx_receipt_tenant_signed
  ON grounding_receipt (tenant_id, signed_at);

-- admin audit read: select * from audit_ledger where action=? order by created_at desc
CREATE INDEX IF NOT EXISTS idx_audit_action
  ON audit_ledger (action, created_at);

-- policy resolution: select * from policy_config where tenant_id=? order by version desc limit 1
CREATE INDEX IF NOT EXISTS idx_policy_tenant_version
  ON policy_config (tenant_id, version);

-- cost roll-up: select sum(estimated_usd) from cost_ledger where tenant_id=? and window_hour like ?
CREATE INDEX IF NOT EXISTS idx_cost_tenant_window
  ON cost_ledger (tenant_id, window_hour);
