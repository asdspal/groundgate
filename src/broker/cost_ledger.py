"""Per-tenant cost telemetry (R-027). Roll-up keyed on (tenant_id, window_hour)
so re-recording the same request is idempotent.
"""

import uuid
from dataclasses import dataclass, field


@dataclass
class CostEvent:
    tenant_id: str
    correlation_id: str
    guardrail_text_units: int = 0
    provider_calls: int = 0
    embedding_tokens: int = 0
    cache_hit: bool = False


@dataclass
class CostLedger:
    rows: dict = field(default_factory=dict)  # (tenant, hour, correlation) -> event

    def record(self, event: CostEvent, window_hour: str) -> None:
        self.rows[(event.tenant_id, window_hour, event.correlation_id)] = event

    def rollup(self, tenant_id: str, window_hour: str) -> dict:
        events = [e for (t, h, _), e in self.rows.items() if t == tenant_id and h == window_hour]
        return {
            "tenant_id": tenant_id,
            "window_hour": window_hour,
            "guardrail_text_units": sum(e.guardrail_text_units for e in events),
            "provider_calls": sum(e.provider_calls for e in events),
            "embedding_tokens": sum(e.embedding_tokens for e in events),
            "cache_hits": sum(1 for e in events if e.cache_hit),
            "requests": len(events),
            "ledger_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{tenant_id}:{window_hour}")),
        }


def estimate_cost_usd(rollup: dict) -> float:
    """USDA-estimate from blueprint Table 5.6a unit prices (all ESTIMATE rows
    carry their provenance in research.md)."""
    return (
        rollup["guardrail_text_units"] * 0.0001
        + rollup["provider_calls"] * 0.025
        + rollup["embedding_tokens"] / 1_000_000 * 0.02
    )
