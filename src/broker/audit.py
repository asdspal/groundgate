"""Audit writer (R-042): exactly one row per refusal, carrying code + correlation id."""

import uuid
from datetime import UTC, datetime
from typing import Protocol

from src.broker.refusals import ReasonCode


class AuditRepo(Protocol):
    def put(self, record: dict) -> None: ...


def write_audit_row(repo: AuditRepo, record: dict) -> dict:
    """Write one audit row. `reason_code` must be a known taxonomy code."""
    code = record.get("reason_code")
    if code is not None and not isinstance(code, ReasonCode):
        try:
            record["reason_code"] = ReasonCode(code)
        except ValueError as exc:
            raise ValueError(f"unknown reason code: {code}") from exc
    row = {
        "audit_id": record.get("audit_id") or str(uuid.uuid4()),
        "at": record.get("at") or datetime.now(UTC).isoformat(),
        **record,
    }
    repo.put(row)
    return row


class InMemoryAuditRepo:
    """Process-local audit repo for local-test; the deployed path writes to the
    audit_ledger table through DynamoRepo."""

    def __init__(self) -> None:
        self.rows: list[dict] = []

    def put(self, record: dict) -> None:
        self.rows.append(record)


default_audit_repo = InMemoryAuditRepo()
