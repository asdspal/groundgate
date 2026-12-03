"""Admin control worker (srd.md W8 and section 5.4; R-026; OD-4, OD-8, OD-20, OD-28).

Two irreversible actions behind an authenticated secops_admin confirmation:
shared_cache_purge and allowlist_promote. The principal comes from the token,
never the body; a missing confirmation or non-admin principal is refused with
REFUSED_UNAUTHORIZED_ADMIN and an audit row; a malformed domain is INVALID_QUERY.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from src.broker.audit import write_audit_row
from src.broker.refusals import ReasonCode, Refusal

DOMAIN_PATTERN = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


class InMemoryAdminStore:
    """Purge/promote backing store for M1; the DynamoDB tables land in M2."""

    def __init__(self):
        self.allowlist: set[str] = set()
        self.purge_count = 0


_DEFAULT_STORE = InMemoryAdminStore()


@dataclass
class AdminRequest:
    principal: str
    roles: tuple = ("caller",)
    confirm_action: bool = False
    confirmation_reason: str = ""
    domain: str | None = None


def _require_confirmed_admin(req: AdminRequest, action: str, target: str, repo) -> None:
    """Raise REFUSED_UNAUTHORIZED_ADMIN unless a confirmed secops_admin call.
    Every outcome writes exactly one audit row."""
    problems = []
    if "secops_admin" not in req.roles:
        problems.append("principal is not secops_admin")
    if req.confirm_action is not True:
        problems.append("confirm_action is not true")
    if not req.confirmation_reason or not req.confirmation_reason.strip():
        problems.append("confirmation_reason is empty")
    if problems:
        write_audit_row(
            repo,
            {
                "reason_code": ReasonCode.REFUSED_UNAUTHORIZED_ADMIN,
                "action": action,
                "target": target,
                "principal": req.principal,
                "decision": "DENY",
                "detail": "; ".join(problems),
            },
        )
        raise Refusal(
            ReasonCode.REFUSED_UNAUTHORIZED_ADMIN,
            f"admin action refused: {'; '.join(problems)}",
        )


def _result(req: AdminRequest, action: str, target: str, repo) -> dict:
    row = write_audit_row(
        repo,
        {
            "reason_code": None,
            "action": action,
            "target": target,
            "principal": req.principal,
            "decision": "ALLOW",
        },
    )
    return {
        "audit_id": row["audit_id"],
        "action": action,
        "decision": "ALLOW",
        "target": target,
        "confirmation_verdict": "confirmed",
        "performed_at": datetime.now(UTC).isoformat(),
    }


def purge_shared_cache(req: AdminRequest, repo, store=None) -> dict:
    """Irreversible shared-cache purge; requires confirmation (OD-4)."""
    store = store or _DEFAULT_STORE
    _require_confirmed_admin(req, "shared_cache_purge", "shared_semantic_cache", repo)
    store.purge_count += 1
    return _result(req, "shared_cache_purge", "shared_semantic_cache", repo)


def promote_allowlist_domain(req: AdminRequest, repo, store=None) -> dict:
    """Promote a domain into the global allowlist; the domain is required,
    validated, echoed in the payload and the audit row (OD-28)."""
    store = store or _DEFAULT_STORE
    domain = (req.domain or "").lower().strip()
    if not domain or not DOMAIN_PATTERN.match(domain):
        write_audit_row(
            repo,
            {
                "reason_code": ReasonCode.INVALID_QUERY,
                "action": "allowlist_promote",
                "target": domain or "<missing>",
                "principal": req.principal,
                "decision": "DENY",
                "detail": "malformed or missing domain",
            },
        )
        raise Refusal(ReasonCode.INVALID_QUERY, f"malformed or missing domain: {domain!r}")
    _require_confirmed_admin(req, "allowlist_promote", domain, repo)
    store.allowlist.add(domain)
    return _result(req, "allowlist_promote", domain, repo)
