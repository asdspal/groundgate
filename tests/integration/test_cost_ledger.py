"""M3.2 acceptance: per-tenant cost telemetry."""

from src.broker.cost_ledger import CostEvent, CostLedger, estimate_cost_usd


def test_record_and_rollup():
    ledger = CostLedger()
    ledger.record(CostEvent(tenant_id="t1", correlation_id="c1", guardrail_text_units=5, provider_calls=1), "2026-12-03T10")
    ledger.record(CostEvent(tenant_id="t1", correlation_id="c2", guardrail_text_units=3, cache_hit=True), "2026-12-03T10")
    rollup = ledger.rollup("t1", "2026-12-03T10")
    assert rollup["guardrail_text_units"] == 8
    assert rollup["provider_calls"] == 1
    assert rollup["cache_hits"] == 1 and rollup["requests"] == 2


def test_rollup_idempotent_per_correlation():
    ledger = CostLedger()
    event = CostEvent(tenant_id="t1", correlation_id="c1", provider_calls=1)
    ledger.record(event, "h1")
    ledger.record(event, "h1")  # same key overwrites, not double-counted
    assert ledger.rollup("t1", "h1")["provider_calls"] == 1


def test_tenant_isolation_in_rollup():
    ledger = CostLedger()
    ledger.record(CostEvent(tenant_id="t1", correlation_id="c1", provider_calls=1), "h1")
    assert ledger.rollup("t2", "h1")["requests"] == 0


def test_cost_estimate_shape():
    ledger = CostLedger()
    ledger.record(CostEvent(tenant_id="t1", correlation_id="c1", provider_calls=1, guardrail_text_units=10), "h1")
    cost = estimate_cost_usd(ledger.rollup("t1", "h1"))
    assert cost > 0
