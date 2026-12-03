"""Structured logging (R-040; OD-10).

Log records carry the correlation id, the tenant id and the reason code only.
Raw queries, raw PII spans and snippet text are never emitted. Where a record
needs the query identity, the SHA-256 query hash is stored instead of the text.
"""

import hashlib
import logging

ALLOWED_FIELDS = {"correlation_id", "tenant_id", "reason_code", "action", "query_hash", "event"}


def query_hash(query: str) -> str:
    """The only persisted form of a query identity: a one-way hash."""
    return hashlib.sha256(query.encode()).hexdigest()[:24]


def get_logger(name: str = "groundgate") -> logging.Logger:
    return logging.getLogger(name)


def log_event(logger: logging.Logger, level: int, event: str, *, correlation_id=None,
              tenant_id=None, reason_code=None, query_h=None, action=None) -> None:
    """Emit one structured record. Only the whitelisted fields are accepted, so
    a raw span cannot leak through a kwargs mistake."""
    record = {"event": event}
    if correlation_id:
        record["correlation_id"] = correlation_id
    if tenant_id:
        record["tenant_id"] = tenant_id
    if reason_code:
        record["reason_code"] = str(reason_code)
    if query_h:
        record["query_hash"] = query_h
    if action:
        record["action"] = action
    assert set(record) <= ALLOWED_FIELDS, f"disallowed log fields: {set(record) - ALLOWED_FIELDS}"
    logger.log(level, "%s", record)
