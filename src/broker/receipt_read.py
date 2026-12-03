"""Receipt reader: GET /v1/receipts/{receipt_id} (R-030; D-025).

Tenant-scoped: a receipt is visible only to the tenant that produced it.
Unknown or cross-tenant ids return 404-shaped outcomes - never existence leaks.
"""

from src.broker.tenancy import scoped_read


class ReceiptNotFound(Exception):
    pass


def read_receipt(repo, receipt_id: str, tenant_id: str) -> dict:
    row = scoped_read(repo, "grounding_receipt", {"receipt_id": receipt_id}, tenant_id)
    if row is None:
        raise ReceiptNotFound(receipt_id)
    return row


def handle_get_receipt(event: dict, repo) -> dict:
    """REST facade shape: path param + derived tenant; never body tenant."""
    tenant = event.get("principal")
    receipt_id = (event.get("path_parameters") or {}).get("receipt_id", "")
    try:
        row = read_receipt(repo, receipt_id, tenant)
    except ReceiptNotFound:
        return {"statusCode": 404, "body": {"error": "receipt not found"}}
    return {"statusCode": 200, "body": row}
