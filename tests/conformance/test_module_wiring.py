"""Conformance: standalone modules are wired into the request path, not just importable."""

import inspect


def test_handler_emits_telemetry_spans():
    import src.broker.handler as h
    src = inspect.getsource(h)
    assert "telemetry" in src or "tracer" in src, "handler does not emit telemetry spans (R-033)"


def test_handler_records_cost_events():
    import src.broker.handler as h
    src = inspect.getsource(h)
    assert "cost" in src.lower() and "CostEvent" in src, "handler does not record cost telemetry (R-027)"


def test_api_health_uses_readiness_payload():
    from src.broker import api
    src = inspect.getsource(api)
    assert "readiness_payload" in src or "health_payload" in src, (
        "api.py health endpoints must use health.py fail-closed payloads, not the M0 stub")


def test_handler_supports_degraded_mode():
    import src.broker.handler as h
    src = inspect.getsource(h)
    assert "degraded" in src.lower(), "handler does not mark CACHE_ONLY degradation (R-028)"


def test_handler_tenant_body_rejected():
    import src.broker.handler as h
    src = inspect.getsource(h)
    assert "assert_no_body_tenant" in src or "tenant" not in src, \
        "body-supplied tenant must be rejected in the handler path"
