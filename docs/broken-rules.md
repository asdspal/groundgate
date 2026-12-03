# Broken-rule log

| rule | what broke during testing | how it was fixed |
|---|---|---|
| Citation membership | The first repair implementation validated schema shape only - a claim citing an invented URL passed because the JSON Schema has no evidence-set knowledge. | Membership check folded into `validate_with_repair` so citation violations count as contract errors and trigger the one repair pass. |
| Zero-evidence on cache hit | The taxonomy sweep's NO_USABLE_EVIDENCE case stopped firing in the full suite: an earlier THROTTLED test had warmed the exact cache for the same query, so the refusal path was never reached. This is correct production behavior - but the test falsely implied the refusal was proven. | Cache state resets per test; the exit-gate now proves the refusal path in isolation. |
| Seed idempotency | `load_schema.py` seed lookups used only the partition key, so composite-key tables (policy_config) raised ValidationException and seeds double-wrote. | Seed keys are built from every key attribute of the table. |
| Empty-receipt validation | The M2.16 answer pipeline validated the contract before signing with `receipt_id: ""`, which the schema rejects - every valid answer 500d. | A placeholder id is validated pre-signature and the final validation re-runs post-signing; the placeholder can never escape because signing failure refuses. |
| Fixture policy mismatch | The intent fixtures carry their own `policy_mode` but the sweep evaluated them all under SAFE_SCRUB, so the STRICT_BLOCK-only R2 rule never fired. | The sweep constructs the policy per-fixture from the fixture's declared mode. |
| Migration idempotency | `list_tables()` returns at most 100 tables; once accumulated test tables overflowed one page, existing tables looked absent and create hit `ResourceInUseException` - the migration silently stopped being idempotent. | Loader paginates `list_tables` on both the up and down paths; tests use per-test unique prefixes. |

## Entry 7: cache tier names violated the frozen schema enum (found by conformance validation)

**What broke:** cache hits stored tier strings `exact`/`semantic`/`shared`, but `answer.schema.json` — the frozen contract — defines the enum `tenant_exact`/`tenant_semantic`/`shared_semantic`. Because hit answers were returned without validation, nothing caught it. Once cache-hit validation was wired (conformance gap 4), every cache hit raised `ContractViolation`.
**Root cause:** the write path and the read path each passed their own tests; no test validated a *served cache hit* against the schema.
**Fix:** tier names aligned to the schema enum in `cache.py`; cache-hit answers are normalized and validated before serving.
**Rule reinforced:** validation on read, not only on write — the consumer side of every contract boundary must validate.

## Entry 8: burst-test premise encoded the wrong W1 ordering

**What broke:** after fixing the SRD ordering (cache lookup before rate limiter), the M1.9 burst test failed with "45 admissions exceed the 10/s ceiling".
**Root cause:** the test fired the *same query* five times per tenant. Under correct ordering the repeats are cache hits that legitimately skip the provider rate limiter — the test had been measuring the buggy ordering.
**Fix:** burst traffic now uses distinct queries (true provider-path pressure), and the taxonomy THROTTLED trigger uses distinct queries for the same reason.
**Rule reinforced:** when a spec-conformance fix breaks a test, check whether the test was asserting the bug.

## Entry 9: the live provider adapter was written against guessed API parameters

**What broke:** `InvokeWebSearchProvider` sent `query`/`maxResults`/`domainIncludeList` and read `snippet`/`Url` — but the real `bedrock-agentcore:InvokeWebSearch` API requires `webSearchId` + `searchQuery`, takes `filters.domainFilter.{include,exclude}`, and returns `results[].{title,url,text,publishedAt}`. Every field was wrong.
**Root cause:** the adapter was never exercised against the real service because the deployed stack ran with `DEMO_MODE=true` — the mock provider hid a completely broken production path. This is the single most important broken-rules entry: *the environment that made the demo green also made the live path untested*.
**Fix:** adapter rewritten against the actual service model (AWS-managed tool `web-search.v1`); regression test asserts the adapter's fields against the live boto3 service model so a service-model mismatch can never silently pass again.
**Rule reinforced:** any code path that can only run in production must be validated against the real API contract before deployment, not after the demo.

## Entry 10: Lambda runtime boto3 predates the InvokeWebSearch API

**What broke:** the first live invocation failed closed (correctly) with `'BedrockAgentCore' object has no attribute 'invoke_web_search'` — the boto3 shipped inside the Lambda Python 3.13 runtime predates the bedrock-agentcore web search API.
**Root cause:** local tests ran against venv boto3 1.44.x; the deployed runtime's bundled boto3 is older. Nothing in the test suite exercised the deployed dependency set.
**Fix:** boto3/botocore 1.44.18 are now bundled into the deployment package in `deploy.sh`, with a comment explaining why.
**Rule reinforced:** the dependency versions you test with must be the dependency versions you deploy; runtime-provided libraries are a version you did not choose.
