"""M2.6 acceptance: trust-tiered write policy."""

import sqlite3

from src.broker.cache import Cache
from src.broker.cache_write import Evidence, capped_ttl, shared_row_for, write


def ev(domain, url, quarantined=False, attack_passed=False):
    return Evidence(url=url, domain=domain, extract="bounded extract", embedding=[1.0],
                    quarantined=quarantined, prompt_attack_passed=attack_passed)


def test_unverified_domain_writes_tenant_only():
    cache = Cache()
    res = write("t1", [ev("random-blog.example.net", "https://random-blog.example.net/x")],
                cache, allowlist={"docs.aws.amazon.com"}, ttl_seconds=3600)
    assert res.tenant_written == 1 and res.shared_written == 0
    assert not cache.vector_store.scan_shared()


def test_allowlisted_attack_passed_writes_shared():
    cache = Cache()
    res = write("t1", [ev("docs.aws.amazon.com", "https://docs.aws.amazon.com/a", attack_passed=True)],
                cache, allowlist={"docs.aws.amazon.com"}, ttl_seconds=3600)
    assert res.shared_written == 1
    assert len(cache.vector_store.scan_shared()) == 1


def test_allowlisted_but_attack_not_passed_stays_tenant_only():
    cache = Cache()
    res = write("t1", [ev("docs.aws.amazon.com", "https://docs.aws.amazon.com/a", attack_passed=False)],
                cache, allowlist={"docs.aws.amazon.com"}, ttl_seconds=3600)
    assert res.shared_written == 0


def test_quarantined_written_to_neither():
    cache = Cache()
    res = write("t1", [ev("docs.aws.amazon.com", "https://docs.aws.amazon.com/a",
                          quarantined=True, attack_passed=True)],
                cache, allowlist={"docs.aws.amazon.com"}, ttl_seconds=3600)
    assert res.tenant_written == 0 and res.shared_written == 0


def test_shared_row_has_no_tenant_and_no_query_text():
    row = shared_row_for(ev("docs.aws.amazon.com", "https://docs.aws.amazon.com/a", attack_passed=True), 60)
    cols = set(row)
    assert "tenant" not in cols and "tenant_id" not in cols
    assert "query" not in cols and "query_text" not in cols
    assert row["partition_key"] == "SHARED"


def test_ttl_capped_at_one_day():
    assert capped_ttl(86400 * 8) == 86400
    assert capped_ttl(300) == 300


def test_write_retries_twice_then_drops():
    cache = Cache()
    calls = {"n": 0}

    class Flaky:
        def put(self, entry):
            calls["n"] += 1
            raise ConnectionError("boom")
    cache.vector_store = Flaky()
    res = write("t1", [ev("x.example.com", "https://x.example.com/1")], cache, set(), 60)
    assert res.dropped == 1 and calls["n"] == 3, "initial write plus exactly two retries"


def test_schema_shared_table_shape():
    c = sqlite3.connect(":memory:")
    from pathlib import Path
    c.executescript(Path("specs/schema.sql").read_text())
    cols = [r[1] for r in c.execute("pragma table_info(shared_semantic_cache)")]
    assert "tenant_id" not in cols and "tenant" not in cols
    assert "query" not in cols and "query_text" not in cols
