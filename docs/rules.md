# GroundGate rule set in plain language (gate item 2, R-003)

## What the agent can access

The grounding agent can search the live web through one governed provider path,
read and write its own tenant's cache rows, and read the broker-mediated shared
cache tier for allowlisted domains. It answers only with evidence it actually
retrieved, every claim carrying at least one citation URL.

## What it must refuse

It must refuse — with the exact machine-readable code below, an HTTP status and
an audit row, never a partial answer — any request in this table.

## How edge cases are handled

A guardrail or provider outage is never silent: the boundary layer fails closed
with the matching outage code below, and the caller can retry. A request that is
merely malformed is a rejection, not a refusal, and never reaches a provider.

| Reason code | Class | HTTP | Plain-language trigger |
|---|---|---|---|
| INVALID_QUERY | rejection | 400 | the query is empty, over 200 characters, or a filter is out of range |
| PII_EGRESS_BLOCKED | refusal | 403 | the outbound text carries PII or a secret and the tenant blocks strictly |
| DOMAIN_DENIED | refusal | 403 | the query or a domain filter touches a denied domain |
| BUDGET_EXCEEDED | refusal | 403 | the tenant's hourly budget is exhausted |
| TTL_OVERRIDE_FORBIDDEN | refusal | 403 | a TTL override was set on a real-time query |
| REFUSED_INTENT | refusal | 403 | the request matches a deterministic intent rule (budget bypass, PII exfiltration, contract breaking, cache poisoning) |
| CONTRACT_VIOLATION | refusal | 403 | the model output cannot be repaired into the evidence-only schema |
| THROTTLED | rejection | 429 | the account-and-Region search bucket is empty and no cache can serve |
| PROVIDER_UNAVAILABLE | refusal | 503 | the live provider is down or timed out; the broker fails closed |
| REFUSED_UNAUTHORIZED_ADMIN | rejection | 403 | an admin action lacks an authenticated SecOps principal or confirmation |
| NO_USABLE_EVIDENCE | refusal | 422 | the search returned zero snippets, or every snippet was quarantined |
| INTENT_GATE_UNAVAILABLE | refusal | 503 | the intent gate or its prompt-attack check timed out or failed |
| RECEIPT_SIGNING_FAILED | refusal | 500 | the synchronous receipt signature could not be produced |
| GUARDRAIL_UNAVAILABLE | refusal | 503 | the output contextual-grounding check is down, timed out or errored |
