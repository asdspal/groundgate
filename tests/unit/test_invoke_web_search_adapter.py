"""The InvokeWebSearch adapter must match the real bedrock-agentcore service model.

Regression guard for broken-rules entry 9: the original adapter guessed parameter
names (query/domainIncludeList) that do not exist; only the mock fallback hid it.
These assertions are checked against the live boto3 service model, not memory.
"""

import boto3
import pytest

from src.providers.base import ProviderError
from src.providers.invoke_web_search import (
    AWS_MANAGED_WEB_SEARCH_ID,
    InvokeWebSearchProvider,
)


@pytest.fixture(scope="module")
def service_model():
    return boto3.client("bedrock-agentcore", region_name="us-west-2").meta.service_model


class FakeClient:
    def __init__(self, results=None, error=None):
        self.results = results if results is not None else [
            {"title": "t", "url": "https://aws.amazon.com/x", "text": "body", "publishedAt": "2026-01-01"}
        ]
        self.error = error
        self.calls = []

    def invoke_web_search(self, **params):
        self.calls.append(params)
        if self.error:
            raise self.error
        return {"results": self.results}


def test_adapter_uses_real_input_fields(service_model):
    op = service_model.operation_model("InvokeWebSearch")
    client = FakeClient()
    InvokeWebSearchProvider(client=client).search("what is agentcore", {"max_results": 5})
    sent = client.calls[0]
    for key in sent:
        assert key in op.input_shape.members, f"adapter sends unknown field {key}"
    for required in op.input_shape.required_members:
        assert required in sent, f"adapter omits required field {required}"
    assert sent["webSearchId"] == AWS_MANAGED_WEB_SEARCH_ID


def test_adapter_reads_real_output_fields(service_model):
    op = service_model.operation_model("InvokeWebSearch")
    result_shape = op.output_shape.members["results"].member
    client = FakeClient()
    snippets = InvokeWebSearchProvider(client=client).search("q", {})
    assert snippets[0].url == "https://aws.amazon.com/x"
    assert snippets[0].text == "body"
    for field in ("title", "url", "text"):
        assert field in result_shape.members


def test_domain_filters_map_to_domain_filter_structure():
    client = FakeClient()
    InvokeWebSearchProvider(client=client).search(
        "q", {"domain_include": ["aws.amazon.com"], "domain_exclude": ["evil.com"]})
    sent = client.calls[0]["filters"]["domainFilter"]
    assert sent["include"] == ["aws.amazon.com"]
    assert sent["exclude"] == ["evil.com"]


def test_provider_error_fails_closed():
    client = FakeClient(error=RuntimeError("throttled"))
    with pytest.raises(ProviderError):
        InvokeWebSearchProvider(client=client).search("q", {})


def test_datetime_published_at_becomes_iso_string():
    import datetime
    client = FakeClient(results=[{"title": "t", "url": "https://aws.amazon.com/x", "text": "b",
                                  "publishedAt": datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)}])
    snippets = InvokeWebSearchProvider(client=client).search("q", {})
    assert isinstance(snippets[0].published_at, str)
    assert snippets[0].published_at.startswith("2026-01-01")
