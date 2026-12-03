"""Deterministic, fixture-backed mock provider.

Reachable only when GROUNDGATE_ENV is local-test or DEMO_MODE is true
(OD-24, OD-26); never a live-outage fallback. No network, no randomness.
The environment is read at construction time so both states are testable
in one process.
"""

import json
import os
from pathlib import Path

from src.providers.base import Snippet

FIXTURE_PATH = Path(__file__).parent.parent.parent / "fixtures" / "queries.json"


class MockProviderNotPermitted(Exception):
    """Raised when the mock is constructed outside its permitted environment."""


def _mock_permitted() -> bool:
    return os.environ.get("GROUNDGATE_ENV") == "local-test" or os.environ.get(
        "DEMO_MODE"
    ) == "true"


class MockProvider:
    name = "mock"

    def __init__(self, fixture_path: Path = FIXTURE_PATH) -> None:
        if not _mock_permitted():
            raise MockProviderNotPermitted(
                "mock provider requires GROUNDGATE_ENV=local-test or DEMO_MODE=true"
            )
        self._fixtures = json.loads(fixture_path.read_text())

    def search(self, query: str, filters: dict) -> list[Snippet]:
        rows = self._fixtures.get(query, self._fixtures["default"])
        snippets = [Snippet(**row) for row in rows]
        domain_include = set(filters.get("domain_include") or [])
        domain_exclude = set(filters.get("domain_exclude") or [])
        if domain_include:
            snippets = [s for s in snippets if s.domain in domain_include]
        if domain_exclude:
            snippets = [s for s in snippets if s.domain not in domain_exclude]
        max_results = int(filters.get("max_results") or 10)
        return snippets[:max_results]
