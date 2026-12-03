"""Provider router with fail-closed P0 behaviour (srd.md W5; R-015; OD-24, OD-26).

P0 selects the sole live provider (InvokeWebSearch). On a provider error or
timeout the router raises Refusal(PROVIDER_UNAVAILABLE) with NO answer and no
retry - the per-provider breaker record is the control. The mock is never
selected as a live-outage fallback; it is only constructable in the gated
environment and never through this router.
"""

import time
from dataclasses import dataclass

from src.broker.refusals import ReasonCode, Refusal
from src.providers.base import ProviderError


@dataclass
class BreakerState:
    consecutive_failures: int = 0
    opened_at: float | None = None


class ProviderRouter:
    def __init__(self, provider) -> None:
        self.provider = provider
        self.breaker = BreakerState()

    @property
    def provider_name(self) -> str:
        return getattr(self.provider, "name", "unknown")

    def search(self, query: str, filters: dict) -> list:
        try:
            results = self.provider.search(query, filters)
        except ProviderError as exc:
            self.breaker.consecutive_failures += 1
            self.breaker.opened_at = time.time()
            raise Refusal(ReasonCode.PROVIDER_UNAVAILABLE, f"live provider failed: {exc}") from exc
        except Exception as exc:
            self.breaker.consecutive_failures += 1
            self.breaker.opened_at = time.time()
            raise Refusal(ReasonCode.PROVIDER_UNAVAILABLE, f"live provider error: {exc}") from exc
        self.breaker.consecutive_failures = 0
        self.breaker.opened_at = None
        return results


def select_provider():
    """The P0 router never constructs the mock. The mock is reachable only by
    direct construction inside its permitted environment (OD-24/26)."""
    from src.providers.invoke_web_search import InvokeWebSearchProvider
    return ProviderRouter(InvokeWebSearchProvider())


def chain(primary=None, secondary=None, config: dict | None = None) -> list:
    """The provider chain (R-016): primary first, secondary only when configured.
    Chain order and breaker thresholds are configuration. The mock is never in
    the chain (OD-26)."""
    config = config or {}
    import os
    links = []
    if primary is not None:
        links.append(ProviderRouter(primary))
    elif os.environ.get("GROUNDGATE_DISABLE_PRIMARY") != "true":  # test hook
        links.append(None)  # lazy: constructed by select_chain in the deployed path
    if secondary is not None:
        links.append(ProviderRouter(secondary))
    elif os.environ.get("SERPER_API_KEY"):
        from src.providers.secondary_provider import SerperProvider
        links.append(ProviderRouter(SerperProvider()))
    return [l for l in links if l is not None]


def search_chain(routers: list, query: str, filters: dict) -> tuple[list, str]:
    """Walk the chain consulting breaker state. Returns (snippets, provider_name).
    If every link is down, raises PROVIDER_UNAVAILABLE - fail closed, no fabrication."""
    last_error = None
    for router in routers:
        if router.breaker.opened_at is not None and router.breaker.consecutive_failures >= 3:
            continue  # breaker open - skip this link
        try:
            results = router.search(query, filters)
            return results, router.provider_name
        except Refusal as exc:
            last_error = exc
            continue
    raise last_error or Refusal(ReasonCode.PROVIDER_UNAVAILABLE, "no provider in chain")


class ChainProvider:
    """Production provider facade: walks the configured chain (primary first,
    secondary only when configured) with breaker state. `name` reflects the
    provider that served the most recent call."""

    def __init__(self) -> None:
        self.name = "chain"
        self._routers = None

    def _ensure(self):
        if self._routers is None:
            routers = chain()
            if not routers:
                from src.providers.invoke_web_search import InvokeWebSearchProvider
                routers = [ProviderRouter(InvokeWebSearchProvider())]
            self._routers = routers
        return self._routers

    def search(self, query: str, filters: dict):
        snippets, serving = search_chain(self._ensure(), query, filters)
        self.name = serving
        return snippets
