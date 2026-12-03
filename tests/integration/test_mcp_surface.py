"""MCP surface tests (M0.6 acceptance)."""

import pytest

from src.broker.mcp import handle_mcp

QUERY = "what changed in the 2026 model release"


@pytest.fixture(autouse=True)
def demo_mode(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")


def test_tools_list_returns_exactly_one_ground_tool():
    resp = handle_mcp({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    tools = resp["result"]["tools"]
    assert len(tools) == 1
    assert tools[0]["name"] == "ground"


def test_tools_call_ground_returns_result():
    resp = handle_mcp(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "ground", "arguments": {"query": QUERY}, "principal": "tenant-demo"},
        }
    )
    assert resp["id"] == 2
    assert "result" in resp
    assert resp["result"]["structuredContent"]["correlation_id"]


def test_null_id_is_echoed():
    resp = handle_mcp({"jsonrpc": "2.0", "id": None, "method": "tools/list"})
    assert resp["id"] is None
    assert resp["jsonrpc"] == "2.0"


def test_unknown_method_returns_jsonrpc_error():
    resp = handle_mcp({"jsonrpc": "2.0", "id": 3, "method": "resources/list"})
    assert "error" in resp
    assert resp["jsonrpc"] == "2.0"
    assert resp["id"] == 3


def test_unknown_tool_returns_jsonrpc_error():
    resp = handle_mcp(
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "search", "arguments": {}}}
    )
    assert resp["error"]["code"] == -32602


def test_invalid_query_returns_jsonrpc_error_not_rest_envelope():
    resp = handle_mcp(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "ground", "arguments": {"query": ""}},
        }
    )
    assert "error" in resp
    assert "retry_after" not in resp["error"]
