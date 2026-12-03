"""Unit tests for the gated mock provider (M0.4)."""

import pytest

from src.providers.mock_provider import MockProvider, MockProviderNotPermitted

QUERY = "what changed in the 2026 model release"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("GROUNDGATE_ENV", raising=False)
    monkeypatch.delenv("DEMO_MODE", raising=False)


def test_mock_forbidden_outside_permitted_env():
    with pytest.raises(MockProviderNotPermitted):
        MockProvider()


def test_mock_permitted_with_demo_mode(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    provider = MockProvider()
    snippets = provider.search(QUERY, {})
    assert len(snippets) == 2
    assert all(s.url.startswith("https://") for s in snippets)


def test_mock_permitted_with_local_test_env(monkeypatch):
    monkeypatch.setenv("GROUNDGATE_ENV", "local-test")
    provider = MockProvider()
    snippets = provider.search(QUERY, {})
    assert snippets[0].domain == "example.com"


def test_mock_is_deterministic(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    provider = MockProvider()
    assert provider.search(QUERY, {}) == provider.search(QUERY, {})


def test_domain_filters(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    provider = MockProvider()
    assert len(provider.search(QUERY, {"domain_exclude": ["news.example.com"]})) == 1
    assert len(provider.search(QUERY, {"domain_include": ["news.example.com"]})) == 1


def test_every_snippet_carries_a_citation_url(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    provider = MockProvider()
    assert all(s.url for s in provider.search("unknown query", {}))
