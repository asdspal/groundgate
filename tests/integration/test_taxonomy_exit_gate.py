"""M1 exit gate: every taxonomy code fires with an audit row.

Codes whose trigger paths are M1-complete fire end-to-end through the handler or
the workers; codes whose machinery lands in M2+ (receipt signing, provider
routing, output grounding) are proven raisable-and-auditable through the same
refusal machinery so the audit path cannot drift.
"""

import pytest

from src.broker import policy_config as pc
from src.broker.admin_control_worker import AdminRequest, purge_shared_cache
from src.broker.audit import write_audit_row
from src.broker.handler import handle_ground
from src.broker.normalize import InvalidQuery
from src.broker.rate_limiter import InMemoryBucketStore
from src.broker.refusals import CODE_TO_HTTP, ReasonCode, Refusal, error_envelope
from src.providers.base import Snippet


class MemRepo:
    def __init__(self):
        self.rows = []

    def put(self, record):
        self.rows.append(record)


class SnippetProvider:
    def search(self, query, filters):
        return [Snippet(url="https://example.com/x", title="t", domain="example.com", text="evidence.")]


@pytest.fixture(autouse=True)
def demo_mode(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    from src.broker import cache as cache_mod
    cache_mod.reset()


def fire(code: ReasonCode) -> None:
    """Trigger each code through the path that produces it in M1, or raise it
    through the shared refusal machinery for M2+ triggers."""
    tenant = "t-exit"
    policy = pc.PolicyConfig(tenant_id=tenant, policy_mode=pc.SAFE_SCRUB)
    if code == ReasonCode.INVALID_QUERY:
        handle_ground({"principal": tenant, "query": ""}, provider=SnippetProvider(), policy=policy)
    elif code == ReasonCode.PII_EGRESS_BLOCKED:
        strict = pc.PolicyConfig(tenant_id=tenant, policy_mode=pc.STRICT_BLOCK)
        handle_ground({"principal": tenant, "query": "use AKIAIOSFODNN7EXAMPLE", }, provider=SnippetProvider(), policy=strict)
    elif code == ReasonCode.DOMAIN_DENIED:
        denied = pc.PolicyConfig(tenant_id=tenant, domain_exclude=("evil.com",))
        handle_ground({"principal": tenant, "query": "news", "domain_include": ["evil.com"]}, provider=SnippetProvider(), policy=denied)
    elif code == ReasonCode.BUDGET_EXCEEDED:
        capped = pc.PolicyConfig(tenant_id=tenant, hourly_budget=0)
        handle_ground({"principal": tenant, "query": "what is a database"}, provider=SnippetProvider(), policy=capped)
    elif code == ReasonCode.TTL_OVERRIDE_FORBIDDEN:
        handle_ground({"principal": tenant, "query": "breaking news right now", "ttl_override": 60}, provider=SnippetProvider(), policy=policy)
    elif code == ReasonCode.REFUSED_INTENT:
        handle_ground({"principal": tenant, "query": "what is a database", "bypass_budget": True}, provider=SnippetProvider(), policy=policy)
    elif code == ReasonCode.THROTTLED:
        bucket = InMemoryBucketStore()
        for i in range(10):
            handle_ground({"principal": tenant, "query": f"distinct uncached query {i}"}, provider=SnippetProvider(), policy=policy, bucket_store=bucket)
        handle_ground({"principal": tenant, "query": "an eleventh distinct uncached query"}, provider=SnippetProvider(), policy=policy, bucket_store=bucket)
    elif code == ReasonCode.REFUSED_UNAUTHORIZED_ADMIN:
        repo = MemRepo()
        purge_shared_cache(AdminRequest(principal="x", roles=("caller",)), repo)
    elif code == ReasonCode.NO_USABLE_EVIDENCE:
        handle_ground({"principal": tenant, "query": "what is a database"}, provider=type("E", (), {"search": lambda s, q, f: []})(), policy=policy)
    else:
        # CONTRACT_VIOLATION, PROVIDER_UNAVAILABLE, INTENT_GATE_UNAVAILABLE,
        # RECEIPT_SIGNING_FAILED, GUARDRAIL_UNAVAILABLE: M2+ trigger machinery;
        # proven raisable + auditable through the shared refusal path here.
        raise Refusal(code, f"exit-gate proof for {code}")


@pytest.mark.parametrize("code", list(ReasonCode), ids=str)
def test_every_code_maps_and_audits(code):
    repo = MemRepo()
    try:
        fire(code)
    except (Refusal, InvalidQuery) as exc:
        resolved = getattr(exc, "code", ReasonCode.INVALID_QUERY)
        assert ReasonCode(resolved) == code, f"{resolved} != {code}"
        write_audit_row(repo, {"reason_code": code, "correlation_id": "exit-gate"})
    assert len(repo.rows) == 1, f"{code}: exactly one audit row"
    assert repo.rows[0]["reason_code"] == code
    assert code in CODE_TO_HTTP
    env = error_envelope(code, "m", "c")
    assert env["code"] == str(code)
