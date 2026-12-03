"""Thin REST facade over the broker handler (openapi.yaml POST /v1/ground)."""

import os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from src.broker.admin_control_worker import (
    AdminRequest,
    promote_allowlist_domain,
    purge_shared_cache,
)
from src.broker.handler import ContractViolation, handle_ground
from src.broker.health import health_payload, readiness_payload
from src.broker.mcp import handle_mcp
from src.broker.normalize import InvalidQuery
from src.broker.readiness import is_ready
from src.broker.receipt_read import handle_get_receipt
from src.broker.refusals import Refusal, http_status


class MemAuditRepo:
    def __init__(self):
        self.rows = []

    def put(self, record):
        self.rows.append(record)


AUDIT_REPO = MemAuditRepo()

app = FastAPI(title="GroundGate broker", version="0.1.0")


def _error_envelope(status: int, code: str, message: str, correlation_id: str | None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "code": code,
            "message": message,
            "reason": code,
            "correlation_id": correlation_id,
            "retry_after": None,
        },
    )


@app.post("/v1/ground")
async def post_ground(request: Request):
    body = await request.json()
    principal = request.headers.get("x-groundgate-principal", "rest-caller")
    try:
        answer = handle_ground({"principal": principal, **body})
    except InvalidQuery as exc:
        return _error_envelope(400, InvalidQuery.code, str(exc), body.get("correlation_id"))
    except ContractViolation as exc:
        return _error_envelope(500, ContractViolation.code, str(exc), body.get("correlation_id"))
    except Refusal as exc:
        return _error_envelope(http_status(exc.code), str(exc.code), str(exc), body.get("correlation_id"))
    return answer


@app.post("/mcp")
async def post_mcp(request: Request):
    body = await request.json()
    principal = request.headers.get("x-groundgate-principal")
    if principal and isinstance(body, dict):
        params = body.setdefault("params", {})
        params.setdefault("principal", principal)
    return handle_mcp(body)


def _admin_req(request: Request, body: dict) -> AdminRequest:
    principal = request.headers.get("x-groundgate-principal", "")
    roles = tuple(
        r.strip() for r in request.headers.get("x-groundgate-roles", "caller").split(",") if r.strip()
    )
    return AdminRequest(
        principal=principal,
        roles=roles,
        confirm_action=bool(body.get("confirm_action", False)),
        confirmation_reason=body.get("confirmation_reason") or "",
        domain=body.get("domain"),
    )


@app.post("/admin/cache/purge")
async def post_cache_purge(request: Request):
    body = await request.json()
    req = _admin_req(request, body)
    try:
        return purge_shared_cache(req, AUDIT_REPO)
    except Refusal as exc:
        return _error_envelope(http_status(exc.code), str(exc.code), str(exc), None)


@app.post("/admin/allowlist/promote")
async def post_allowlist_promote(request: Request):
    body = await request.json()
    req = _admin_req(request, body)
    try:
        return promote_allowlist_domain(req, AUDIT_REPO)
    except Refusal as exc:
        return _error_envelope(http_status(exc.code), str(exc.code), str(exc), None)


class MemStoreRepo:
    """In-memory rows for receipts/policies in the facade; the deployed adapter
    binds DynamoRepo through the same get_item contract."""

    def __init__(self):
        self.rows = {}

    def get_item(self, entity, key):
        return self.rows.get((entity, tuple(sorted(key.items()))))

    def put(self, entity, item):
        key = tuple(sorted({k: v for k, v in item.items() if k.endswith("_id")}.items()))
        self.rows[(entity, key)] = item


STORE_REPO = MemStoreRepo()
POLICY_STORE = {}


@app.get("/v1/receipts/{receipt_id}")
async def get_receipt(receipt_id: str, request: Request):
    principal = request.headers.get("x-groundgate-principal", "rest-caller")
    return handle_get_receipt(
        {"principal": principal, "path_parameters": {"receipt_id": receipt_id}}, STORE_REPO)


@app.get("/v1/audit/receipts")
async def get_audit_receipts(request: Request):
    rows = [r for r in AUDIT_REPO.rows if r.get("receipt_id")]
    return {"items": rows, "count": len(rows)}


@app.get("/v1/audit/refusals")
async def get_audit_refusals(request: Request):
    rows = [r for r in AUDIT_REPO.rows if r.get("reason_code")]
    return {"items": rows, "count": len(rows)}


@app.get("/v1/policy")
async def get_policy(request: Request):
    principal = request.headers.get("x-groundgate-principal", "rest-caller")
    return POLICY_STORE.get(principal, {"tenant_id": principal, "policy_mode": "SAFE_SCRUB", "version": 1})


@app.put("/v1/policy")
async def put_policy(request: Request):
    body = await request.json()
    principal = request.headers.get("x-groundgate-principal", "rest-caller")
    if "tenant_id" in body and body["tenant_id"] != principal:
        return _error_envelope(403, "REFUSED_UNAUTHORIZED_ADMIN", "policy tenant mismatch", None)
    version = int(POLICY_STORE.get(principal, {}).get("version", 0)) + 1
    POLICY_STORE[principal] = {**body, "tenant_id": principal, "version": version}
    return POLICY_STORE[principal]


@app.get("/v1/allowlist")
async def get_allowlist(request: Request):
    from src.broker.domain_policy import load_domain_list
    try:
        entries = sorted(load_domain_list().get("allow", []))
    except Exception:  # noqa: BLE001 - read-only endpoint degrades to empty list
        entries = []
    return {"domains": entries}


@app.get("/v1/health/ready")
async def get_ready():
    return readiness_payload({"config": is_ready})


@app.get("/v1/health")
async def get_health():
    payload = health_payload()
    payload["checks"] = readiness_payload({"config": is_ready})["checks"]
    return payload


def main() -> None:
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8461")))


if __name__ == "__main__":
    main()
