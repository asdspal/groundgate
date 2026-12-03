"""M3.1 acceptance: spans per boundary decision + CloudWatch metrics."""

import pytest

from src.broker.telemetry import (
    METRIC_NAMES,
    InMemoryMetricEmitter,
    InMemorySpanExporter,
    Tracer,
)


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    from src.broker import cache as cache_mod
    cache_mod.reset()


def test_metric_names_cover_required_set():
    for required in ["CacheHitRatio", "RefusalCount", "GuardrailTextUnits",
                     "TokenSpend", "BucketHeadroom", "BudgetHeadroom"]:
        assert required in METRIC_NAMES
    assert len(METRIC_NAMES) >= 6


def test_span_per_boundary_decision():
    exporter = InMemorySpanExporter()
    emitter = InMemoryMetricEmitter()
    tracer = Tracer(exporter=exporter, emitter=emitter)
    import src.broker.telemetry as tel
    tel.default_tracer = tracer
    with tracer.span("gateway_call", component="gateway"):
        pass
    with tracer.span("broker.normalize", component="normalize", outcome="ok"):
        pass
    with tracer.span("broker.intent_gate", component="intent", outcome="allowed"):
        pass
    with tracer.span("broker.egress_gate", component="egress", outcome="scrubbed"):
        pass
    with tracer.span("guardrail.check", component="guardrail"):
        pass
    with tracer.span("store.exact_cache", component="store"):
        pass
    names = [s.name for s in exporter.spans]
    assert len(names) == 6
    assert any("guardrail" in n for n in names) and any("store" in n for n in names)


def test_no_raw_query_in_span_attributes():
    tracer = Tracer(exporter=InMemorySpanExporter())
    with tracer.span("broker.normalize", component="normalize", query="raw user query with PII"):
        pass
    span = tracer.exporter.spans[0]
    assert "query" not in span.attributes, "R-040: raw query never in a span attribute"
    assert "raw user query" not in str(span.attributes)


def test_missing_exporter_degrades_to_noop(monkeypatch):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    tracer = Tracer(exporter=None)
    with tracer.span("x", component="c"):
        pass  # no raise


def test_metrics_emit_refusal_count_per_reason():
    emitter = InMemoryMetricEmitter()
    tracer = Tracer(emitter=emitter)
    tracer.metric("RefusalCount", 1, {"reason_code": "REFUSED_INTENT"})
    tracer.metric("CacheHitRatio", 0.42)
    names = [m["name"] for m in emitter.metrics]
    assert "RefusalCount" in names and "CacheHitRatio" in names
    refusal = next(m for m in emitter.metrics if m["name"] == "RefusalCount")
    assert refusal["dimensions"]["reason_code"] == "REFUSED_INTENT"


def test_unknown_metric_rejected():
    emitter = InMemoryMetricEmitter()
    with pytest.raises(AssertionError):
        emitter.emit("NotARealMetric", 1)
