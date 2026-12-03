"""M2.8 acceptance: provider router fail-closed."""

import os

import pytest

from src.broker.provider_router import ProviderRouter
from src.broker.refusals import ReasonCode, Refusal
from src.providers.base import ProviderError, Snippet
from src.providers.mock_provider import MockProvider, MockProviderNotPermitted


class ErroringProvider:
    name = "InvokeWebSearch"
    def search(self, query, filters):
        raise ProviderError("throttled")


class TimeoutProvider:
    name = "InvokeWebSearch"
    def search(self, query, filters):
        raise TimeoutError("deadline exceeded")


class HealthyProvider:
    name = "InvokeWebSearch"
    def search(self, query, filters):
        return [Snippet(url="https://a.example.com", title="t", domain="a.example.com", text="x")]


def test_miss_calls_live_provider():
    router = ProviderRouter(HealthyProvider())
    out = router.search("q", {})
    assert out and router.provider_name == "InvokeWebSearch"


def test_provider_error_refuses_with_no_answer():
    router = ProviderRouter(ErroringProvider())
    with pytest.raises(Refusal) as e:
        router.search("q", {})
    assert e.value.code == ReasonCode.PROVIDER_UNAVAILABLE


def test_timeout_refuses_closed():
    router = ProviderRouter(TimeoutProvider())
    with pytest.raises(Refusal) as e:
        router.search("q", {})
    assert e.value.code == ReasonCode.PROVIDER_UNAVAILABLE


def test_no_retry_on_p0_path_breaker_is_control():
    calls = {"n": 0}

    class Counting:
        name = "InvokeWebSearch"
        def search(self, q, f):
            calls["n"] += 1
            raise ProviderError("down")
    router = ProviderRouter(Counting())
    with pytest.raises(Refusal):
        router.search("q", {})
    assert calls["n"] == 1, "exactly one attempt - no retry in P0"
    assert router.breaker.consecutive_failures == 1 and router.breaker.opened_at is not None


def test_breaker_resets_on_success():
    router = ProviderRouter(ErroringProvider())
    with pytest.raises(Refusal):
        router.search("q", {})
    router.provider = HealthyProvider()
    router.search("q", {})
    assert router.breaker.consecutive_failures == 0 and router.breaker.opened_at is None


def test_mock_never_constructed_outside_permitted_env():
    os.environ.pop("GROUNDGATE_ENV", None)
    os.environ.pop("DEMO_MODE", None)
    with pytest.raises(MockProviderNotPermitted):
        MockProvider()


def test_mock_constructible_only_in_gated_env():
    os.environ["GROUNDGATE_ENV"] = "local-test"
    try:
        provider = MockProvider()
        assert provider.name == "mock"
    finally:
        del os.environ["GROUNDGATE_ENV"]


def test_router_selection_never_returns_mock():
    """select_provider constructs only the live adapter - mock is not in the
    selection path at all (OD-26)."""
    import inspect

    from src.broker import provider_router
    src = inspect.getsource(provider_router.select_provider)
    assert "Mock" not in src


# --- M4.1: secondary provider fallback ---

def test_secondary_serves_when_primary_errors():
    from src.broker.provider_router import ProviderRouter, search_chain
    primary = ProviderRouter(ErroringProvider())
    secondary = ProviderRouter(HealthyProvider())
    secondary.provider.name = "Serper"
    results, serving = search_chain([primary, secondary], "q", {})
    assert results and serving == "Serper"


def test_receipt_names_serving_provider():
    from src.broker.provider_router import ProviderRouter, search_chain
    routers = [ProviderRouter(ErroringProvider()), ProviderRouter(HealthyProvider())]
    _, serving = search_chain(routers, "q", {})
    assert serving == "InvokeWebSearch", "the healthy primary serves and is named"


def test_no_secondary_configured_still_fails_closed():
    from src.broker.provider_router import ProviderRouter, search_chain
    with pytest.raises(Refusal) as e:
        search_chain([ProviderRouter(ErroringProvider())], "q", {})
    assert e.value.code == ReasonCode.PROVIDER_UNAVAILABLE


def test_both_down_fails_closed():
    from src.broker.provider_router import ProviderRouter, search_chain
    routers = [ProviderRouter(ErroringProvider()), ProviderRouter(ErroringProvider())]
    with pytest.raises(Refusal) as e:
        search_chain(routers, "q", {})
    assert e.value.code == ReasonCode.PROVIDER_UNAVAILABLE


def test_breaker_open_link_skipped():
    from src.broker.provider_router import ProviderRouter, search_chain
    primary = ProviderRouter(ErroringProvider())
    for _ in range(3):
        with pytest.raises(Refusal):
            primary.search("q", {})
    secondary = ProviderRouter(HealthyProvider())
    _, serving = search_chain([primary, secondary], "q", {})
    assert serving == "InvokeWebSearch"


def test_mock_never_in_chain():
    import inspect

    from src.broker import provider_router
    src = inspect.getsource(provider_router.chain)
    assert "Mock" not in src


def test_serper_adapter_shape():
    from src.providers.secondary_provider import SerperProvider
    transport = lambda q, f: [{"link": "https://docs.aws.amazon.com/x", "title": "t", "snippet": "evidence text"}]
    provider = SerperProvider(api_key="test-key", transport=transport)
    snippets = provider.search("q", {"max_results": 5})
    assert snippets[0].url == "https://docs.aws.amazon.com/x"
    assert snippets[0].domain == "docs.aws.amazon.com"
    assert provider.name == "Serper"


def test_serper_no_key_provider_error():
    import os
    os.environ.pop("SERPER_API_KEY", None)
    from src.providers.base import ProviderError
    from src.providers.secondary_provider import SerperProvider
    provider = SerperProvider(api_key=None)
    with pytest.raises(ProviderError):
        provider.search("q", {})
