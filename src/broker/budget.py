"""Per-tenant hourly budget cap (R-008; schema.sql budget_ledger; D-002).

One atomic conditional write per reservation keyed on (tenant_id, window_hour).
A failed request releases its reservation so a retry is not double-charged.
"""

import threading
from datetime import UTC, datetime

from src.broker.refusals import ReasonCode, Refusal


def current_window() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H")


class BudgetStore:
    """Protocol-ish base; DynamoDB-backed implementation lands with M2 tables."""

    def conditional_increment(self, tenant_id: str, window: str, cap: int) -> bool: ...
    def decrement(self, tenant_id: str, window: str) -> None: ...
    def get(self, tenant_id: str, window: str) -> int: ...


class InMemoryBudgetStore(BudgetStore):
    """Thread-safe in-memory store for tests and the local demo."""

    def __init__(self):
        self._rows: dict[tuple[str, str], int] = {}
        self._lock = threading.Lock()

    def conditional_increment(self, tenant_id: str, window: str, cap: int) -> bool:
        with self._lock:
            key = (tenant_id, window)
            used = self._rows.get(key, 0)
            if used >= cap:
                return False
            self._rows[key] = used + 1
            return True

    def decrement(self, tenant_id: str, window: str) -> None:
        with self._lock:
            key = (tenant_id, window)
            if self._rows.get(key, 0) > 0:
                self._rows[key] -= 1

    def get(self, tenant_id: str, window: str) -> int:
        with self._lock:
            return self._rows.get((tenant_id, window), 0)




class DynamoBudgetStore(BudgetStore):
    """DynamoDB-backed ledger: one atomic conditional write per reservation.

    Table key schema: pk = tenant_id (S), sk = window_hour (S); counter `used` (N).
    The conditional write is the only mutation path - no read-then-write, so two
    concurrent requests cannot both pass at the cap.
    """

    def __init__(self, table_name: str, endpoint_url: str | None = None, region: str = "us-west-2"):
        import boto3

        kwargs = {"region_name": region}
        if endpoint_url:
            kwargs["endpoint_url"] = endpoint_url
            kwargs["aws_access_key_id"] = "local"
            kwargs["aws_secret_access_key"] = "local"
        self._table = boto3.resource("dynamodb", **kwargs).Table(table_name)

    def conditional_increment(self, tenant_id: str, window: str, cap: int) -> bool:
        from botocore.exceptions import ClientError

        try:
            self._table.update_item(
                Key={"pk": tenant_id, "sk": window},
                UpdateExpression="ADD used :one",
                ConditionExpression="attribute_not_exists(used) OR used < :cap",
                ExpressionAttributeValues={":one": 1, ":cap": cap},
            )
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def decrement(self, tenant_id: str, window: str) -> None:
        from botocore.exceptions import ClientError

        try:
            self._table.update_item(
                Key={"pk": tenant_id, "sk": window},
                UpdateExpression="ADD used :neg",
                ConditionExpression="used > :zero",
                ExpressionAttributeValues={":neg": -1, ":zero": 0},
            )
        except ClientError as exc:
            if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise

    def get(self, tenant_id: str, window: str) -> int:
        resp = self._table.get_item(Key={"pk": tenant_id, "sk": window})
        return int(resp.get("Item", {}).get("used", 0))


_DEFAULT_STORE = InMemoryBudgetStore()


def reserve(tenant_id: str, window_hour: str, cap: int, store: BudgetStore | None = None) -> bool:
    """One atomic conditional write. Returns False at the cap (row unchanged)."""
    store = store or _DEFAULT_STORE
    return store.conditional_increment(tenant_id, window_hour, cap)


def release(tenant_id: str, window_hour: str, store: BudgetStore | None = None) -> None:
    (store or _DEFAULT_STORE).decrement(tenant_id, window_hour)


def enforce_budget(tenant_id: str, cap: int, store: BudgetStore | None = None) -> str:
    """Reserve one unit or raise Refusal(BUDGET_EXCEEDED). Returns the window."""
    window = current_window()
    if cap <= 0 or not reserve(tenant_id, window, cap, store):
        raise Refusal(ReasonCode.BUDGET_EXCEEDED, f"tenant hourly budget exhausted ({cap}/h)")
    return window
