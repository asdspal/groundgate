"""OpenTelemetry spans + CloudWatch metrics (srd.md section 13; R-033).

One span per boundary decision. No raw query text in any span attribute (R-040)
- attributes are allowlisted. A missing exporter degrades to a no-op, never a
request failure.
"""

import os
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

METRIC_NAMES = [
    "CacheHitRatio",
    "RefusalCount",        # dimensioned per reason code
    "GuardrailTextUnits",
    "TokenSpend",
    "BucketHeadroom",
    "BudgetHeadroom",
    "ProviderLatencyMs",
    "QuarantinedSnippets",
]

ALLOWED_SPAN_ATTRIBUTES = {
    "component", "outcome", "reason_code", "cache_tier", "volatility_class",
    "tenant_hash", "usable_count", "correlation_id",
}


@dataclass
class Span:
    name: str
    attributes: dict = field(default_factory=dict)
    start_ms: float = 0.0
    end_ms: float = 0.0

    @property
    def duration_ms(self) -> float:
        return self.end_ms - self.start_ms


class InMemorySpanExporter:
    def __init__(self) -> None:
        self.spans: list[Span] = []

    def export(self, span: Span) -> None:
        self.spans.append(span)


class InMemoryMetricEmitter:
    def __init__(self) -> None:
        self.metrics: list[dict] = []

    def emit(self, name: str, value: float, dimensions: dict | None = None) -> None:
        assert name in METRIC_NAMES, f"unknown metric: {name}"
        self.metrics.append({"name": name, "value": value, "dimensions": dimensions or {}})


class Tracer:
    """Wraps each W1 step in a span. Attributes outside the allowlist are dropped
    - raw query text can never reach the trace (R-040)."""

    def __init__(self, exporter=None, emitter=None) -> None:
        endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
        self.exporter = exporter or (InMemorySpanExporter() if endpoint else None)
        self.emitter = emitter or InMemoryMetricEmitter()

    @contextmanager
    def span(self, name: str, **attributes):
        clean = {k: v for k, v in attributes.items() if k in ALLOWED_SPAN_ATTRIBUTES}
        span = Span(name=name, attributes=clean, start_ms=time.time() * 1000)
        try:
            yield span
        finally:
            span.end_ms = time.time() * 1000
            if self.exporter is not None:
                try:
                    self.exporter.export(span)
                except Exception:  # noqa: BLE001, S110 - telemetry never fails a request
                    pass  # nosec: intentional no-op degradation

    def metric(self, name: str, value: float, dimensions: dict | None = None) -> None:
        try:
            self.emitter.emit(name, value, dimensions)
        except Exception:  # noqa: BLE001, S110 - telemetry never fails a request
            pass


default_tracer = Tracer()
