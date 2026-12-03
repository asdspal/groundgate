"""Lambda adapter for the broker (M0.8 walking skeleton).

Handles three event shapes:
1. AgentCore Gateway Lambda-target invocation: the event is the tool input
   arguments object; the return value is the tool result.
2. A raw MCP JSON-RPC envelope (direct invoke / tests).
3. A Lambda Function URL HTTP event for the thin REST facade.
"""

import json
import os
import sys

# Bundled dependencies live next to the sources in the deployment package.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.broker.handler import handle_ground
from src.broker.mcp import handle_mcp
from src.broker.normalize import InvalidQuery


def _http_response(status: int, payload: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(payload),
    }


def lambda_handler(event, context):
    if not isinstance(event, dict):
        return {"error": "unsupported event"}

    # Function URL / HTTP event
    if "rawPath" in event or "httpMethod" in event:
        path = event.get("rawPath") or event.get("path") or ""
        headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
        principal = headers.get("x-groundgate-principal", "rest-caller")
        try:
            body = json.loads(event.get("body") or "{}")
        except json.JSONDecodeError:
            return _http_response(400, {"code": "INVALID_QUERY", "message": "body must be JSON"})
        if path.endswith("/mcp"):
            params = body.setdefault("params", {}) if isinstance(body, dict) else {}
            if isinstance(params, dict):
                params.setdefault("principal", principal)
            return _http_response(200, handle_mcp(body))
        if path.endswith("/v1/health/ready"):
            return _http_response(200, {"ready": True, "checks": {"config": True}})
        if path.endswith("/v1/health"):
            return _http_response(200, {
                "status": "ok",
                "provider_breakers": {"mock": "closed"},
                "cache_hit_ratio": 0.0,
                "budget_headroom": 1.0,
                "bucket_headroom": 1.0,
            })
        # default: POST /v1/ground
        try:
            answer = handle_ground({"principal": principal, **body})
        except InvalidQuery as exc:
            return _http_response(400, {
                "code": "INVALID_QUERY", "message": str(exc), "reason": "INVALID_QUERY",
                "correlation_id": body.get("correlation_id"), "retry_after": None,
            })
        return _http_response(200, answer)

    # Raw MCP JSON-RPC envelope
    if event.get("jsonrpc") == "2.0":
        return handle_mcp(event)

    # Gateway Lambda-target tool invocation: event is the tool arguments object
    principal = event.pop("principal", None) or event.pop("tenant_id", None) or "gateway-caller"
    try:
        return handle_ground({"principal": principal, **event})
    except InvalidQuery as exc:
        return {"error": str(exc), "reason_code": InvalidQuery.code}
