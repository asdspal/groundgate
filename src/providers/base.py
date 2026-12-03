"""Provider protocol shared by every search adapter (srd.md W5)."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Snippet:
    url: str
    title: str
    domain: str
    text: str
    published_at: str | None = None


class ProviderError(Exception):
    """A live provider error or timeout; the broker fails closed with it."""


class SearchProvider(Protocol):
    def search(self, query: str, filters: dict) -> list[Snippet]:
        """Return provider evidence snippets. Side-effect-free."""
        ...
