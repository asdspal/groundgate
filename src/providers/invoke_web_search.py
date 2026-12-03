"""Adapter from the SearchProvider protocol to the AgentCore Web Search tool
(srd.md W5; R-015). Invokes the AWS-managed web search tool `web-search.v1`
through bedrock-agentcore:InvokeWebSearch. The query is bound by the caller's
scrubbed text plus the domain/date filters; results are bounded by max_results.
"""

import os

from src.providers.base import ProviderError, Snippet

AWS_MANAGED_WEB_SEARCH_ID = "web-search.v1"


def _serialize_date(value):
    """boto3 returns timestamp fields as datetime objects; the answer contract
    carries ISO strings (or null)."""
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


class InvokeWebSearchProvider:
    name = "InvokeWebSearch"

    def __init__(self, client=None, timeout_seconds: float = 4.0, web_search_id: str = AWS_MANAGED_WEB_SEARCH_ID) -> None:
        if client is None:  # pragma: no cover - constructed in the deployed path
            import boto3
            client = boto3.client("bedrock-agentcore", region_name=os.environ.get("AWS_REGION", "us-west-2"))
        self.client = client
        self.timeout_seconds = timeout_seconds
        self.web_search_id = web_search_id

    def search(self, query: str, filters: dict) -> list[Snippet]:
        domain_filter = {}
        if filters.get("domain_include"):
            domain_filter["include"] = sorted(filters["domain_include"])
        if filters.get("domain_exclude"):
            domain_filter["exclude"] = sorted(filters["domain_exclude"])
        params = {
            "webSearchId": self.web_search_id,
            "searchQuery": query,
            "maxResults": int(filters.get("max_results") or 10),
        }
        if domain_filter:
            params["filters"] = {"domainFilter": domain_filter}
        try:
            response = self.client.invoke_web_search(**params)
        except Exception as exc:
            raise ProviderError(str(exc)) from exc
        rows = response.get("results") or []
        return [
            Snippet(
                url=row.get("url") or "",
                title=row.get("title") or "",
                domain=(row.get("url") or "").split("/")[2] if row.get("url") else "",
                text=(row.get("text") or "")[:2000],
                published_at=_serialize_date(row.get("publishedAt")),
            )
            for row in rows
        ]
