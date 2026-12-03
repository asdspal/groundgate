#!/usr/bin/env python3
"""Live proof: one real grounded answer with real citation URLs through the deployed Gateway.

Usage: .venv/bin/python scripts/live_proof.py [dev]
Captures evidence of the production path: no DEMO_MODE, live InvokeWebSearch provider,
real citation URLs, schema-valid answer, signed receipt.
"""

import json
import sys

sys.path.insert(0, ".")
sys.path.insert(0, "tests/integration")

from sigv4 import gateway_url_from_outputs, signed_post

from src.contract.repair import validate_answer


def main() -> int:
    environment = sys.argv[1] if len(sys.argv) > 1 else "dev"
    url = gateway_url_from_outputs(environment)
    if not url:
        print("FAIL: no gateway url in build outputs - deploy first")
        return 1

    query = "What is Amazon Bedrock AgentCore?"
    print(f"[live] gateway: {url}")
    print(f"[live] query:   {query}")

    tools = signed_post(url, {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    names = [t["name"] for t in tools.get("result", {}).get("tools", [])]
    print(f"[live] tools:   {names}")
    assert len(names) == 1 and names[0].endswith("___ground"), f"unexpected tool surface: {names}"

    call = signed_post(url, {
        "jsonrpc": "2.0", "id": 2, "method": "tools/call",
        "params": {"name": names[0], "arguments": {"query": query}},
    })
    result = call.get("result", {})
    content = result.get("content", [])
    assert content, f"empty tool result: {json.dumps(call)[:400]}"
    answer = json.loads(content[0]["text"])

    print(f"[live] answer:  {answer['answer'][:200]}")
    print(f"[live] sources: {[s['url'] for s in answer['sources']]}")
    print(f"[live] receipt: {answer['receipt_id']}")
    print(f"[live] tier:    {answer['cache_tier']}  corroboration: {answer['corroboration_status']}")

    errors = validate_answer(answer)
    assert not errors, f"answer violates the schema: {errors}"
    assert answer["sources"], "no citation URLs"
    for src in answer["sources"]:
        assert "example.com" not in src["url"], f"fixture URL leaked - mock provider still live: {src['url']}"
        assert src["url"].startswith("https://"), f"non-https citation: {src['url']}"
    assert len(answer["receipt_id"]) > 16, "receipt id missing or trivial"
    print("[live] PASS: real grounded answer with real citations, schema-valid, signed receipt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
