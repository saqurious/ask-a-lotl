import asyncio

import httpx
import pytest
from app.clients.openalex import OpenAlexClient, OpenAlexError
from app.pipeline.normalize import keyword_hash, normalize_terms
from app.pipeline.retrieve import FileCache, parse_work, rebuild_abstract, retrieve


def work(n, title=None):
    return {"id": f"https://openalex.org/W{n}", "display_name": title or f"Paper {n}",
            "abstract_inverted_index": {"reef": [1], "A": [0]}, "topics": []}


def ok(request):
    start = sum(map(ord, request.url.params["filter"])) * 100
    return httpx.Response(200, json={"results": [work(start + i) for i in range(25)],
                                     "meta": {"count": 25, "cost_usd": 0.001}})


def run(text, handler, cache=None, refresh=False):
    async def go():
        transport = httpx.MockTransport(handler)
        async with OpenAlexClient("test-key", transport=transport, backoff=0) as client:
            return await retrieve(text, client, cache, refresh)

    return asyncio.run(go())


def test_normalize():
    assert normalize_terms("+ Biochar, biochar; Urban  Runoff,, AND | x:y, fifth, sixth") == [
        "biochar", "urban runoff", "and x y", "fifth"]
    assert keyword_hash(["a", "b"]) == keyword_hash(["b", "a"])
    with pytest.raises(ValueError):
        normalize_terms(" , ;")


def test_abstract():
    assert rebuild_abstract({"reef": [1, 3], "A": [0], "near": [2]}) == "A reef near reef"
    assert rebuild_abstract(None) == ""


def test_authors():
    raw = work(1) | {"authorships": [{"author": {"display_name": "Ada Lee"}}, {"author": {}}]}
    assert parse_work(raw).authors == ["Ada Lee"]


def test_pool_is_capped_pair_first_and_cached(tmp_path):
    seen = []

    def handler(request):
        seen.append(request)
        return ok(request)

    cache = FileCache(tmp_path)
    pool = run("a, b, c, d", handler, cache)
    assert len(seen) == 10 and len(pool.works) == 60
    assert all(" + " in w.matched[0] for w in pool.works)
    assert round(pool.cost_usd, 3) == 0.01
    assert seen[0].headers["authorization"] == "Bearer test-key"
    assert "test-key" not in str(seen[0].url)
    again = run("d, c, b, a", handler, cache)
    assert again.from_cache and len(seen) == 10


def test_duplicate_titles_merge():
    def handler(request):
        n = len(request.url.params["filter"])
        return httpx.Response(200, json={"results": [work(n, "Same  Title")], "meta": {}})

    assert len(run("a, bb", handler).works) == 1


def test_partial_failure_is_not_cached(tmp_path):
    def handler(request):
        if " AND " in request.url.params["filter"]:
            return httpx.Response(500)
        return ok(request)

    pool = run("a, b", handler, FileCache(tmp_path))
    assert pool.warnings and pool.works and not list(tmp_path.glob("v2-*.json"))


def test_stale_cache_when_openalex_is_down(tmp_path):
    cache = FileCache(tmp_path)
    run("a, b", ok, cache)
    pool = run("a, b", lambda request: httpx.Response(503), cache, refresh=True)
    assert pool.stale and pool.works


def test_bad_key_fails_without_retry():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(401, text="bad key")

    with pytest.raises(OpenAlexError, match="401"):
        run("a", handler)
    assert len(calls) == 1
