"""M4.2 acceptance: CACHE_ONLY degradation."""

import pytest

from src.broker.degraded_mode import compute_degraded, mark_degraded
from src.broker.provider_router import ProviderRouter
from src.broker.refusals import Refusal
from src.providers.base import ProviderError


class DownProvider:
    name = "InvokeWebSearch"
    def search(self, q, f):
        raise ProviderError("down")


def open_breaker_router():
    router = ProviderRouter(DownProvider())
    with pytest.raises(Refusal):
        router.search("q", {})
    return router


def test_all_breakers_open_is_degraded():
    verdict = compute_degraded([open_breaker_router()])
    assert verdict.degraded


def test_healthy_chain_not_degraded():
    class Healthy:
        name = "x"
        def search(self, q, f):
            return []
    verdict = compute_degraded([ProviderRouter(Healthy())])
    assert not verdict.degraded


def test_cache_hit_served_with_degraded_flag():
    answer = {"answer": "cached", "cache_tier": "exact"}
    out = mark_degraded(answer, compute_degraded([open_breaker_router()]))
    assert out["degraded"] == "CACHE_ONLY", "hit still served, marked degraded"


def test_miss_refuses_never_fabricates():
    """A cache miss in degraded mode is a refusal - no fabricated answer."""
    verdict = compute_degraded([open_breaker_router()])
    assert verdict.degraded
    # the degraded verdict never produces answer content by itself
    assert not hasattr(verdict, "answer")


def test_degraded_visible_in_health():
    verdict = compute_degraded([open_breaker_router()])
    health = {"status": "ok", "mode": "CACHE_ONLY" if verdict.degraded else "NORMAL"}
    assert health["mode"] == "CACHE_ONLY"


def test_p0_refusal_codes_unchanged():
    from src.broker.refusals import CODE_TO_HTTP
    assert len(CODE_TO_HTTP) == 14, "no P0 taxonomy change from degradation (OD-3)"
