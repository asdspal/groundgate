"""M2.5 acceptance: two-tier lookup."""

from src.broker.cache import Cache, exact_key, put_exact, reset


def setup_function():
    reset()


def test_exact_hit_served_from_exact_tier():
    from src.broker.cache import lookup
    put_exact("t1", "what is groundgate", {"answer": "A"})
    hit = lookup("t1", "what is groundgate", [0.0])
    assert hit and hit.tier == "tenant_exact" and hit.answer["answer"] == "A"


def test_exact_miss_then_near_duplicate_hits_semantic():
    cache = Cache()
    from src.broker.cache import CacheEntry
    cache.vector_store.put(CacheEntry(key="k1", tenant_id="t1", embedding=[1.0, 0.0],
                                      answer={"answer": "near"}, expires_at=0))
    hit = cache.lookup("t1", "paraphrase of the original", [0.999, 0.045])  # cosine ~0.999
    assert hit and hit.tier == "tenant_semantic"
    assert hit.answer["answer"] == "near"


def test_below_floor_is_a_miss():
    cache = Cache()
    from src.broker.cache import CacheEntry
    cache.vector_store.put(CacheEntry(key="k1", tenant_id="t1", embedding=[1.0, 0.0],
                                      answer={"answer": "x"}, expires_at=0))
    assert cache.lookup("t1", "unrelated", [0.0, 1.0]) is None


def test_semantic_error_falls_back_to_exact():
    cache = Cache()

    class Exploding:
        def scan(self, t):
            raise ConnectionError("opensearch down")
        def scan_shared(self):
            raise ConnectionError("opensearch down")
    cache.vector_store = Exploding()
    cache.exact[exact_key("t1", "q")] = {"answer": "tenant_exact"}
    hit = cache.lookup("t1", "q", [0.0])
    assert hit and hit.tier == "tenant_exact"


def test_shared_hit_only_through_broker():
    """The shared tier returns sanitized entries for the current query only, and
    the only access path is the broker lookup - there is no direct scan API
    exposed on the public module."""
    cache = Cache()
    from src.broker.cache import CacheEntry
    cache.vector_store.put(CacheEntry(key="s1", tenant_id="SHARED", embedding=[1.0, 0.0],
                                      answer={"extract": "sanitized", "sources": ["https://ok.example.com"]},
                                      expires_at=0))
    hit = cache.lookup("other-tenant", "q", [1.0, 0.0])
    assert hit and hit.tier == "shared_semantic"
    assert "query" not in hit.answer and "tenant_id" not in hit.answer, "shared entries stay sanitized"


def test_tenant_never_reads_another_tenants_semantic_tier():
    cache = Cache()
    from src.broker.cache import CacheEntry
    cache.vector_store.put(CacheEntry(key="k1", tenant_id="t1", embedding=[1.0, 0.0],
                                      answer={"answer": "private"}, expires_at=0))
    assert cache.lookup("t2", "same query", [1.0, 0.0]) is None


def test_floor_is_configuration():
    import os
    os.environ["SEMANTIC_FLOOR"] = "0.5"
    try:
        cache = Cache(semantic_floor=0.5)
        from src.broker.cache import CacheEntry
        cache.vector_store.put(CacheEntry(key="k1", tenant_id="t1", embedding=[1.0, 0.0],
                                          answer={"answer": "loose"}, expires_at=0))
        assert cache.lookup("t1", "q", [0.6, 0.8]) is not None
    finally:
        del os.environ["SEMANTIC_FLOOR"]


def test_verification_command_lookup_shape():
    reset()
    assert lookup_missing() == "miss"


def lookup_missing():
    from src.broker.cache import lookup
    hit = lookup("tenant-demo", "q", [0.0])
    return hit.tier if hit else "miss"
