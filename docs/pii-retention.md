# PII and secret retention policy (R-040; OD-10; D-004)

## The no-raw-PII rule

No raw PII span or secret is ever written to a log record, a receipt row, a
cache row or an audit row - at any log level, including debug. The scrubber
returns text only (no mask map), so a raw span cannot be re-hydrated downstream
because it is never persisted anywhere (OD-10).

## Per-field retention bounds

| Field | Retention | Form |
|---|---|---|
| raw query text | never persisted | processed in memory only |
| query hash | entry TTL of its cache row (max 24h) | SHA-256 truncated to 24 hex chars |
| scrubbed query | provider call lifetime only; never logged | typed placeholders only |
| cached extract text | max 24h TTL (D-004), volatility TTLs are shorter | scrubbed form only |
| embeddings/metadata | deleted at entry TTL expiry alongside the extract | no separate longer retention |
| receipt rows | tenant retention window; carry query_hash, never the query | signed, append-only |
| audit rows | tenant retention window; carry reason codes and principals | append-only |
| log records | correlation id, tenant id, reason code, action, query_hash only | structured JSON |

## Aggregate bounds

The cache is an ephemeral response cache, not a general web index (OD-7): no
bulk crawling, no corpus export, citation URLs preserved on every extract.
Aggregates in metrics are counts and ratios only - never text.

## Enforcement

`tests/security/test_no_raw_pii_in_logs.py` scans every captured log record at
every level, plus the answer payload, after a request carrying raw email and
AWS-key fixtures. The structured logging module whitelists its fields so a
kwargs mistake cannot smuggle a raw span into a record.
