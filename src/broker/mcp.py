"""MCP JSON-RPC 2.0 surface (srd.md section 5.2/5.4; design-spec D-027).

Exactly one tool is discoverable: `ground` (boundary gate item 1). The MCP
surface never reuses the REST error envelope; failures are JSON-RPC error
objects carrying `jsonrpc` and `id` (the id may be null and is echoed).
"""

from typing import Any

from src.broker.handler import handle_ground
from src.broker.normalize import InvalidQuery
from src.providers.base import ProviderError

GROUND_TOOL = {
    "name": "ground",
    "description": (
        "Ground a short query in governed, citation-backed web evidence. "
        "Returns a schema-valid evidence-only answer with a signed receipt id."
    ),
    "inputSchema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["query"],
        "properties": {
            "query": {"type": "string", "minLength": 1, "maxLength": 200},
            "max_results": {"type": "integer", "minimum": 1, "maximum": 25, "default": 10},
            "domain_include": {"type": "array", "maxItems": 100, "items": {"type": "string"}},
            "domain_exclude": {"type": "array", "maxItems": 100, "items": {"type": "string"}},
        },
    },
}

METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
SERVER_ERROR = -32000


def _error(rpc_id: Any, code: int, message: str, data: dict | None = None) -> dict:
    err: dict[str, Any] = {"code": code, "message": message}
    if data:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": rpc_id, "error": err}


def _result(rpc_id: Any, result: Any) -> dict:
    return {"jsonrpc": "2.0", "id": rpc_id, "result": result}


def handle_mcp(request: dict) -> dict:
    rpc_id = request.get("id")
    if request.get("jsonrpc") != "2.0":
        return _error(rpc_id, INVALID_PARAMS, "jsonrpc must be '2.0'")
    method = request.get("method")

    if method == "tools/list":
        return _result(rpc_id, {"tools": [GROUND_TOOL]})

    if method == "tools/call":
        params = request.get("params") or {}
        if params.get("name") != "ground":
            return _error(rpc_id, INVALID_PARAMS, "unknown tool", {"name": params.get("name")})
        arguments = params.get("arguments") or {}
        event = {
            "principal": params.get("principal") or arguments.pop("principal", "mcp-caller"),
            **arguments,
        }
        try:
            answer = handle_ground(event)
        except InvalidQuery as exc:
            return _error(rpc_id, INVALID_PARAMS, str(exc), {"reason_code": InvalidQuery.code})
        except ProviderError as exc:
            return _error(rpc_id, SERVER_ERROR, str(exc), {"reason_code": "PROVIDER_UNAVAILABLE"})
        except Exception as exc:  # noqa: BLE001 - fail closed as a JSON-RPC error object
            return _error(rpc_id, INTERNAL_ERROR, "internal broker error", {"detail": type(exc).__name__})
        return _result(
            rpc_id,
            {
                "content": [{"type": "text", "text": answer["answer"]}],
                "structuredContent": answer,
            },
        )

    return _error(rpc_id, METHOD_NOT_FOUND, f"method not found: {method}")
