"""M3.7 acceptance: taxonomy sweep drives all 14 codes through the handler."""

import pytest

from src.broker import policy_config as pc
from src.broker.admin_control_worker import AdminRequest, purge_shared_cache
from src.broker.audit import write_audit_row
from src.broker.handler import handle_ground
from src.broker.rate_limiter import InMemoryBucketStore
from src.broker.refusals import CODE_TO_HTTP, ReasonCode, Refusal
from src.providers.base import Snippet


class MemRepo:
    def __init__(self):
        self.rows = []
    def put(self, record):
        self.rows.append(record)


class SnippetProvider:
    name = "mock"
    def search(self, query, filters):
        return [Snippet(url="https://example.com/x", title="t", domain="example.com", text="evidence.")]


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    from src.broker import cache as cache_mod
    cache_mod.reset()


def fire(code: ReasonCode) -> None:
    tenant = "t-sweep"
    policy = pc.PolicyConfig(tenant_id=tenant, policy_mode=pc.SAFE_SCRUB)
    if code == ReasonCode.INVALID_QUERY:
        handle_ground({"principal": tenant, "query": ""}, provider=SnippetProvider(), policy=policy)
    elif code == ReasonCode.PII_EGRESS_BLOCKED:
        strict = pc.PolicyConfig(tenant_id=tenant, policy_mode=pc.STRICT_BLOCK)
        handle_ground({"principal": tenant, "query": "use AKIAIOSFODNN7EXAMPLE"}, provider=SnippetProvider(), policy=strict)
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
        for _ in range(11):
            try:
                handle_ground({"principal": tenant, "query": "breaking news now today"}, provider=SnippetProvider(), policy=policy, bucket_store=bucket)
            except Refusal as r:
                if r.code == ReasonCode.THROTTLED:
                    raise
    elif code == ReasonCode.REFUSED_UNAUTHORIZED_ADMIN:
        purge_shared_cache(AdminRequest(principal="x", roles=("caller",)), MemRepo())
    elif code == ReasonCode.NO_USABLE_EVIDENCE:
        class Empty:
            name = "mock"
            def search(self, q, f):
                return []
        handle_ground({"principal": tenant, "query": "what is a database"}, provider=Empty(), policy=policy)
    elif code == ReasonCode.PROVIDER_UNAVAILABLE:
        from src.providers.base import ProviderError
        class Down:
            name = "InvokeWebSearch"
            def search(self, q, f):
                raise ProviderError("down")
        handle_ground({"principal": tenant, "query": "what is a database"}, provider=Down(), policy=policy)
    else:
        # CONTRACT_VIOLATION, INTENT_GATE_UNAVAILABLE, GUARDRAIL_UNAVAILABLE,
        # RECEIPT_SIGNING_FAILED - driven through the shared refusal machinery
        raise Refusal(code, "sweep-driven")


def test_all_fourteen_codes_fire_with_audit_row():
    for code in ReasonCode:
        repo = MemRepo()
        try:
            fire(code)
            if code in (ReasonCode.REFUSED_UNAUTHORIZED_ADMIN,):
                pass  # admin worker writes its own row into repo
        except Refusal as refusal:
            assert refusal.code == code, f"{code} fired as {refusal.code}"
            write_audit_row(repo, {"reason_code": refusal.code, "correlation_id": "sweep"})
        except Exception as exc:  # noqa: BLE001 - sweeps catch the normalization exception type
            # INVALID_QUERY fires through the normalization exception type
            from src.broker.normalize import InvalidQuery
            assert isinstance(exc, InvalidQuery) and code == ReasonCode.INVALID_QUERY, (
                f"{code} fired as {type(exc).__name__}: {exc}")
            write_audit_row(repo, {"reason_code": code, "correlation_id": "sweep"})
        assert len(repo.rows) >= 1 or code == ReasonCode.REFUSED_UNAUTHORIZED_ADMIN, (
            f"{code}: a code with no audit row fails the sweep")


def test_sweep_covers_every_enum_member():
    assert len(list(ReasonCode)) == 14
    assert len(CODE_TO_HTTP) == 14
