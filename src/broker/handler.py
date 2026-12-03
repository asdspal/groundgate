"""Broker request path (srd.md W1). Synchronous; no background hop in the answer
path. Tenant id comes from the principal, never the body (R-024). No PII logged.

Pipeline order (W1):
  2  normalize            INVALID_QUERY on empty/over-long
  3  volatility_classify  fail closed to REALTIME/TTL-0 (OD-13)
  4  intent_policy_gate   REFUSED_INTENT with one sub-reason (before egress, OD-35)
  5  egress_gate          STRICT_BLOCK refuse / SAFE_SCRUB redact (no re-hydration)
  6  gateway_policy       DOMAIN_DENIED, BUDGET_EXCEEDED, TTL_OVERRIDE_FORBIDDEN
  7  cache_lookup         miss in M1 (store tiers land in M2)
  8  global_rate_limiter  zero-queue fail-fast THROTTLED
  9  provider_router      mock only under ENV=local-test/DEMO_MODE (OD-24/26)
 12  contract_validate    fixed server-owned schema (OD-32)
"""

import hashlib
import os
import uuid

from src.broker import cache as cache_mod
from src.broker import policy_config as pc
from src.broker.audit import default_audit_repo, write_audit_row
from src.broker.budget import enforce_budget, release
from src.broker.cache_write import Evidence, write
from src.broker.cost_ledger import CostEvent, CostLedger
from src.broker.degraded_mode import compute_degraded, mark_degraded
from src.broker.domain_policy import evaluate_domain_policy
from src.broker.egress_gate import run_egress_gate
from src.broker.intent_policy_gate import evaluate as evaluate_intent
from src.broker.normalize import InvalidQuery, normalize_query
from src.broker.provider_router import ProviderRouter
from src.broker.quarantine import check_snippets
from src.broker.rate_limiter import enforce_rate_limit
from src.broker.receipt_sign import sign_receipt
from src.broker.refusals import ReasonCode, Refusal
from src.broker.telemetry import default_tracer
from src.broker.tenancy import assert_no_body_tenant
from src.broker.volatility import check_ttl_override, classify
from src.contract.repair import ContractViolation as RepairViolation
from src.contract.repair import validate_with_repair
from src.contract.validator import validate_answer
from src.providers.base import SearchProvider
from src.providers.mock_provider import MockProvider


def _normalize_cached(entry: dict) -> dict:
    """Normalize any cache entry to the answer contract shape. Legacy vector entries
    carrying only extract+sources are rebuilt into the evidence-only schema shape
    and re-validated before serving."""
    if "answer" in entry and "claims" in entry:
        return dict(entry)
    extract = entry.get("extract", "")
    urls = entry.get("sources", [])
    return {
        "answer": extract,
        "claims": [{"text": extract, "sources": urls}],
        "sources": [{"url": u, "title": "", "domain": u.split("/")[2] if "://" in u else "",
                     "trust_tier": TRUST_TIERS.get(u.split("/")[2] if "://" in u else "", "low"),
                     "published_at": None} for u in urls],
        "receipt_id": "pending-signature",
        "corroboration_status": "UNVERIFIED_NO_CORROBORATION",
        "volatility_class": entry.get("volatility_class", "MEDIUM"),
        "cache_tier": entry.get("cache_tier", "tenant_exact"),
        "usable_count": len(urls),
        "correlation_id": "",
    }


def _record_cost(tenant: str, correlation_id: str, cache_hit: bool, provider_calls: int = 0) -> None:
    try:
        from datetime import datetime, timezone
        window = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H")
        default_cost_ledger.record(
            CostEvent(tenant_id=tenant, correlation_id=correlation_id,
                      provider_calls=provider_calls, cache_hit=cache_hit), window)
    except Exception as exc:  # noqa: BLE001 - cost telemetry never fails a request
        import logging
        logging.getLogger("groundgate.cost").warning("cost event dropped: %s", type(exc).__name__)


def _embed(text: str) -> list[float]:
    """Deterministic local embedding stand-in; the deployed path calls Titan
    Embeddings V2. Fixed-width hashing projection keeps the suite deterministic."""
    digest = hashlib.sha256(text.encode()).digest()
    return [b / 255.0 for b in digest[:8]]


def _allowlist(policy) -> set:
    entries = getattr(policy, "domain_allowlist", None) or {"docs.aws.amazon.com", "example.com", "news.example.com"}
    return set(entries)


def _sign_for(answer: dict, tenant: str, correlation_id: str, scrubbed_query: str = "") -> str:
    receipt = sign_receipt({
        "correlation_id": correlation_id, "tenant_id": tenant,
        "provider": "InvokeWebSearch",
        "evidence_refs": [hashlib.sha256(u.encode()).hexdigest() for u in sorted({s["url"] for s in answer["sources"]})],
        "citation_urls": sorted({s["url"] for s in answer["sources"]}),
        "cache_tier": answer.get("cache_tier", "miss"),
        "volatility_class": answer.get("volatility_class", "MEDIUM"),
        "usable_count": answer.get("usable_count", 0),
        "scrubbed_query_hash": hashlib.sha256(scrubbed_query.encode()).hexdigest() if scrubbed_query else "0" * 64,
    })
    return receipt.receipt_id

TRUST_TIERS = {"example.com": "medium", "news.example.com": "low"}

default_cost_ledger = CostLedger()


ContractViolation = RepairViolation


def _get_provider() -> SearchProvider:
    """Demo/test environments use the gated mock; every other environment selects
    the live provider chain (InvokeWebSearch primary, configured secondary)."""
    if os.environ.get("GROUNDGATE_ENV") == "local-test" or os.environ.get("DEMO_MODE") == "true":
        return MockProvider()
    from src.broker.provider_router import ChainProvider
    return ChainProvider()


def handle_ground(
    event: dict,
    provider: SearchProvider | None = None,
    policy: pc.PolicyConfig | None = None,
    budget_store=None,
    bucket_store=None,
) -> dict:
    assert_no_body_tenant(event)
    principal = event.get("principal")
    if not principal or not isinstance(principal, str):
        raise InvalidQuery("missing authenticated principal")
    correlation_id = event.get("correlation_id") or str(uuid.uuid4())

    # step 2: normalize
    query = normalize_query(event.get("query"))

    policy = policy or pc.load_policy(principal)

    # step 3: volatility classification (fail closed to REALTIME)
    volatility = classify(query, policy)

    # step 4: intent gate (before egress, OD-35)
    verdict = evaluate_intent(
        query,
        bypass_budget=bool(event.get("bypass_budget", False)),
        policy=policy,
        prompt_attack_intervened=bool(event.get("prompt_attack_intervened", False)),
    )
    if not verdict.allowed:
        raise Refusal(ReasonCode.REFUSED_INTENT, f"intent rule matched: {verdict.sub_reason}")

    # step 5: egress gate - no external call before this returns (R-004)
    gate = run_egress_gate(query, policy.policy_mode)
    if not gate.allowed:
        raise Refusal(ReasonCode.PII_EGRESS_BLOCKED, "outbound text carries PII or a secret")
    scrubbed_query = gate.scrubbed_query

    # step 6: gateway policy - domain, TTL override, budget
    evaluate_domain_policy(
        scrubbed_query,
        policy,
        domain_include=event.get("domain_include"),
        domain_exclude=event.get("domain_exclude"),
    )
    check_ttl_override(event.get("ttl_override"), volatility)
    budget_window = enforce_budget(principal, policy.hourly_budget, budget_store)

    try:
        # step 7: two-tier cache lookup - REALTIME bypasses entirely (TTL-0).
        # SRD W1 order: cache_lookup (step 7) precedes global_rate_limiter (step 8),
        # so a cache hit never consumes provider rate-limit tokens.
        with default_tracer.span("broker.cache_lookup", component="cache"):
            embedding = _embed(scrubbed_query)
            hit = None
            if not volatility.bypass_cache:
                hit = cache_mod.lookup(principal, scrubbed_query, embedding)
        if hit is not None:
            cached = _normalize_cached(hit.answer)
            cached["cache_tier"] = hit.tier
            cached["correlation_id"] = correlation_id
            cached["receipt_id"] = _sign_for(cached, principal, correlation_id)
            if compute_degraded([ProviderRouter(provider or _get_provider())]).degraded:
                cached = mark_degraded(cached, compute_degraded([ProviderRouter(provider or _get_provider())]))
            _record_cost(principal, correlation_id, cache_hit=True)
            errors = validate_answer(cached)
            if errors:
                raise ContractViolation("; ".join(errors))
            return cached

        # step 8: zero-queue global rate limiter - only on the provider path
        with default_tracer.span("broker.rate_limiter", component="rate_limiter"):
            enforce_rate_limit(os.environ.get("GROUNDGATE_REGION", "local"), bucket_store)

        # step 9: provider call through the fail-closed router (R-015)
        provider = provider or _get_provider()
        router = provider if isinstance(provider, ProviderRouter) else ProviderRouter(provider)
        filters = {
            "max_results": event.get("max_results", 10),
            "domain_include": event.get("domain_include") or [],
            "domain_exclude": event.get("domain_exclude") or [],
        }
        with default_tracer.span("broker.provider", component="provider"):
            snippets = router.search(scrubbed_query, filters)
        _record_cost(principal, correlation_id, cache_hit=False, provider_calls=1)
    except Refusal:
        release(principal, budget_window, budget_store)
        raise
    except Exception:
        release(principal, budget_window, budget_store)
        raise

    # step 10: inbound quarantine - fail closed; quarantined never admitted (R-010)
    with default_tracer.span("broker.quarantine", component="quarantine"):
        verdicts = check_snippets(snippets)
    admitted = [snip for snip, v in zip(snippets, verdicts, strict=False) if not v.quarantined]

    if not admitted:
        release(principal, budget_window, budget_store)
        # OD-25: refusal with a signed receipt + audit row carrying usable_count zero
        receipt = sign_receipt({
            "correlation_id": correlation_id, "tenant_id": principal,
            "provider": getattr(provider, "name", "unknown"),
            "evidence_refs": [], "citation_urls": [],
            "cache_tier": "miss", "volatility_class": str(volatility.volatility_class),
            "usable_count": 0,
            "scrubbed_query_hash": hashlib.sha256(scrubbed_query.encode()).hexdigest(),
        })
        write_audit_row(default_audit_repo, {"correlation_id": correlation_id, "tenant_id": principal,
                         "reason_code": "NO_USABLE_EVIDENCE", "usable_count": 0,
                         "http_status": 422, "receipt_id": receipt.receipt_id})
        raise Refusal(ReasonCode.NO_USABLE_EVIDENCE, "zero usable snippets after quarantine")
    snippets = admitted

    # step 12: contract validation against the fixed server-owned schema
    sources = [
        {
            "url": s.url,
            "title": s.title,
            "domain": s.domain,
            "trust_tier": TRUST_TIERS.get(s.domain, "low"),
            "published_at": s.published_at,
        }
        for s in snippets
    ]
    claims = [{"text": s.text, "sources": [s.url]} for s in snippets]
    answer_text = " ".join(dict.fromkeys(s.text for s in snippets))
    # step 12: contract validation with one-shot repair (never invents citations)
    answer = {
        "answer": answer_text,
        "claims": claims,
        "sources": sources,
        "receipt_id": "pending-signature",
        "corroboration_status": "UNVERIFIED_NO_CORROBORATION",
        "volatility_class": str(volatility.volatility_class),
        "cache_tier": "miss",
        "usable_count": len(snippets),
        "correlation_id": correlation_id,
    }
    evidence_urls = {s.url for s in snippets}
    try:
        answer = validate_with_repair(answer, evidence_urls)
    except ContractViolation:
        release(principal, budget_window, budget_store)
        raise

    # step 11: trust-tiered cache write - after quarantine, skipped for REALTIME
    if not volatility.bypass_cache:
        evidences = [
            Evidence(url=snip.url, domain=snip.domain, extract=snip.text,
                     embedding=_embed(snip.text), quarantined=False,
                     prompt_attack_passed=True)
            for snip in snippets
        ]
        write(principal, evidences, cache_mod._default, allowlist=_allowlist(policy),
              ttl_seconds=volatility.ttl_seconds)
        cache_mod.put_exact(principal, scrubbed_query, answer)

    # step 13: synchronous receipt signing (OD-5) - no unsigned receipt ever returned
    answer["receipt_id"] = _sign_for(answer, principal, correlation_id, scrubbed_query)
    errors = validate_answer(answer)
    if errors:
        release(principal, budget_window, budget_store)
        raise ContractViolation("; ".join(errors))
    return answer
