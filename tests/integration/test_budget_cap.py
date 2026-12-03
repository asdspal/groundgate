"""M1.8 acceptance: per-tenant hourly budget cap.

Runs against DynamoDB Local when reachable (localhost:8100; canonical 8000 is
occupied on this host) and falls back to the in-memory store otherwise. Both
paths share the same atomic conditional-write semantics.
"""

import concurrent.futures
import uuid

import pytest

from src.broker import policy_config as pc
from src.broker.budget import (
    DynamoBudgetStore,
    InMemoryBudgetStore,
    current_window,
    release,
    reserve,
)
from src.broker.handler import handle_ground
from src.broker.refusals import ReasonCode, Refusal

ENDPOINT = "http://localhost:8100"
TABLE = "groundgate-test-budget-ledger"


def dynamo_store_or_skip():
    try:
        import boto3

        client = boto3.client(
            "dynamodb", endpoint_url=ENDPOINT, region_name="us-west-2",
            aws_access_key_id="local", aws_secret_access_key="local",
        )
        client.list_tables()
    except Exception as exc:  # noqa: BLE001 - any connection failure means local is down
        pytest.skip(f"DynamoDB Local not reachable on localhost:8100 ({type(exc).__name__})")
    try:
        client.create_table(
            TableName=TABLE,
            KeySchema=[
                {"AttributeName": "pk", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "pk", "AttributeType": "S"},
                {"AttributeName": "sk", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )
    except client.exceptions.ResourceInUseException:
        pass
    return DynamoBudgetStore(TABLE, endpoint_url=ENDPOINT)


@pytest.fixture(params=["memory", "dynamo"])
def store(request):
    if request.param == "memory":
        return InMemoryBudgetStore()
    return dynamo_store_or_skip()


@pytest.fixture(autouse=True)
def demo_mode(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")


def test_cap_blocks_next_request_and_row_unchanged(store):
    tenant = f"t-{uuid.uuid4().hex[:8]}"
    window = current_window()
    assert reserve(tenant, window, 2, store)
    assert reserve(tenant, window, 2, store)
    assert store.get(tenant, window) == 2
    assert not reserve(tenant, window, 2, store), "at the cap the reservation fails"
    assert store.get(tenant, window) == 2, "the ledger row is unchanged at the cap"


def test_release_allows_retry_after_failure(store):
    tenant = f"t-{uuid.uuid4().hex[:8]}"
    window = current_window()
    assert reserve(tenant, window, 1, store)
    assert not reserve(tenant, window, 1, store)
    release(tenant, window, store)
    assert reserve(tenant, window, 1, store), "a released reservation is not double-charged"


def test_concurrent_reservations_never_exceed_cap(store):
    tenant = f"t-{uuid.uuid4().hex[:8]}"
    window = current_window()
    cap = 10

    def attempt(_):
        return reserve(tenant, window, cap, store)

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(attempt, range(50)))
    assert sum(results) == cap, "exactly cap reservations succeed under concurrency"
    assert store.get(tenant, window) == cap


def test_handler_refuses_budget_exceeded_with_zero_provider_calls(store):
    from src.providers.base import Snippet

    class SnippetProvider:
        def __init__(self):
            self.calls = []

        def search(self, query, filters):
            self.calls.append(query)
            return [Snippet(url="https://example.com/x", title="t", domain="example.com", text="evidence.")]

    tenant = f"t-{uuid.uuid4().hex[:8]}"
    provider = SnippetProvider()
    policy = pc.PolicyConfig(tenant_id=tenant, hourly_budget=1)
    handle_ground({"principal": tenant, "query": "what is a database"}, provider=provider, policy=policy, budget_store=store)
    assert len(provider.calls) == 1
    with pytest.raises(Refusal) as exc_info:
        handle_ground({"principal": tenant, "query": "what is a database"}, provider=provider, policy=policy, budget_store=store)
    assert exc_info.value.code == ReasonCode.BUDGET_EXCEEDED
    assert len(provider.calls) == 1, "no provider call once the cap is hit"


def test_failed_request_releases_reservation_in_handler(store):
    class EmptyProvider:
        def search(self, query, filters):
            return []

    tenant = f"t-{uuid.uuid4().hex[:8]}"
    policy = pc.PolicyConfig(tenant_id=tenant, hourly_budget=1)
    with pytest.raises(Refusal) as exc_info:
        handle_ground({"principal": tenant, "query": "what is a database"}, provider=EmptyProvider(), policy=policy, budget_store=store)
    assert exc_info.value.code == ReasonCode.NO_USABLE_EVIDENCE
    # the reservation was released: the ledger is back at zero for the window
    assert store.get(tenant, current_window()) == 0
