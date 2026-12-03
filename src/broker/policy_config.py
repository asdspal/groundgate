"""Tenant policy configuration ( egress mode, domain lists, budget cap, TTLs ).

In M1 the config is in-memory defaults overridable per tenant; the DynamoDB-backed
loader lands with the store work in M2. The model never chooses these values.
"""

from dataclasses import dataclass

STRICT_BLOCK = "STRICT_BLOCK"
SAFE_SCRUB = "SAFE_SCRUB"


@dataclass(frozen=True)
class PolicyConfig:
    tenant_id: str
    policy_mode: str = SAFE_SCRUB
    domain_include: tuple = ()
    domain_exclude: tuple = ()
    hourly_budget: int = 100
    ttl_low_seconds: int = 86400  # 24h cap per OD-7/D-004
    ttl_medium_seconds: int = 3600
    ttl_high_seconds: int = 300
    semantic_floor: float = 0.85
    prompt_attack_floor: float = 0.5
    reasoning_model_id: str = ""
    version: int = 1
    roles: tuple = ("caller",)


_DEFAULTS: dict[str, dict] = {}


def load_policy(tenant_id: str) -> PolicyConfig:
    overrides = _DEFAULTS.get(tenant_id, {})
    return PolicyConfig(tenant_id=tenant_id, **overrides)


def _set_policy_for_test(tenant_id: str, **overrides) -> None:
    """Test hook: override a tenant policy in-process."""
    _DEFAULTS[tenant_id] = overrides
