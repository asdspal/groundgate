"""Secondary live provider (R-016). Same SearchProvider protocol behind the same
adapter interface. The API key comes from the environment, never the repo.
"""

import json
import os
import urllib.request

from src.providers.base import ProviderError, Snippet


class SerperProvider:
    """Serper.dev Google Search API - the concrete secondary of OD-26. In tests
    the transport is injected; the deployed path posts with the env key."""

    name = "Serper"

    def __init__(self, api_key: str | None = None, transport=None, timeout_seconds: float = 4.0) -> None:
        self.api_key = api_key or os.environ.get("SERPER_API_KEY")
        self.transport = transport
        self.timeout_seconds = timeout_seconds

    def search(self, query: str, filters: dict) -> list[Snippet]:
        if not self.api_key:
            raise ProviderError("secondary provider key not configured")
        if self.transport is not None:
            rows = self.transport(query, filters)
        else:  # pragma: no cover - deployed path
            req = urllib.request.Request(
                "https://google.serper.dev/search",
                data=json.dumps({"q": query, "num": int(filters.get("max_results") or 10)}).encode(),
                headers={"X-API-KEY": self.api_key, "Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                    rows = json.loads(resp.read()).get("organic", [])
            except Exception as exc:
                raise ProviderError(str(exc)) from exc
        return [
            Snippet(
                url=row.get("link") or row.get("url") or "",
                title=row.get("title", ""),
                domain=(row.get("link") or row.get("url") or "").split("/")[2] if (row.get("link") or row.get("url")) else "",
                text=(row.get("snippet") or "")[:2000],
                published_at=row.get("date"),
            )
            for row in rows
        ]
