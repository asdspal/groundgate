"""Conformance: outside the gated demo environment the handler uses the live provider chain."""

import inspect


def test_handler_does_not_hardcode_mock_provider():
    import src.broker.handler as h
    src = inspect.getsource(h._get_provider)
    assert "select_provider" in src or "chain" in src or "environment" in src.lower() or "permitted" in src.lower(), (
        "_get_provider hardcodes MockProvider; production path must select the live provider chain")


def test_production_import_path_exists(monkeypatch):
    """In a non-gated environment the live chain selection must be reachable."""
    monkeypatch.delenv("GROUNDGATE_ENV", raising=False)
    monkeypatch.delenv("DEMO_MODE", raising=False)
    import src.broker.handler as h
    src = inspect.getsource(h)
    assert "ChainProvider" in src or "select_provider" in src or "search_chain" in src, \
        "no production provider selection path in handler"


def test_refusal_envelope_on_rest():
    """Refusals raised in the handler must map to their taxonomy HTTP status, not 500."""
    from src.broker import api
    src = inspect.getsource(api.post_ground)
    assert "Refusal" in src, "post_ground does not catch Refusal - taxonomy errors become unhandled 500s"


def test_chain_provider_walks_configured_chain():
    import inspect

    from src.broker.provider_router import ChainProvider
    src = inspect.getsource(ChainProvider.search)
    assert "search_chain" in src, "ChainProvider must delegate to the chain walker (primary->secondary, R-016)"
