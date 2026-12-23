"""The API with a fake OpenAlex and a fake model, so no keys or network are needed."""
import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.clients.llm import LLMError, LLMReply
from app.clients.openalex import OpenAlexClient
from app.config import Settings
from app.main import create_app
from app.pipeline.orchestrator import explore
from app.pipeline.retrieve import FileCache


def raw_work(n: int) -> dict:
    keys = ["A1", "A2"] if n < 10 else ["B1", "B2"]
    return {
        "id": f"https://openalex.org/W{n}", "display_name": f"Paper {n}",
        "publication_year": 2025, "doi": None, "cited_by_count": 0,
        "authorships": [{"author": {"display_name": "A. Author"}}],
        "primary_location": {"landing_page_url": f"https://journal.example/{n}"},
        "abstract_inverted_index": {"Some": [0], "findings": [1]},
        "topics": [{"id": f"https://openalex.org/{k}", "display_name": f"Topic {k}",
                    "score": 0.5, "field": {"display_name": "Field"}} for k in keys],
    }


def fake_openalex(status: int = 200, works: int = 20) -> OpenAlexClient:
    def answer(request: httpx.Request) -> httpx.Response:
        if status != 200:
            return httpx.Response(status, text="secret detail from upstream")
        return httpx.Response(200, json={"results": [raw_work(n) for n in range(works)]})

    return OpenAlexClient("key", transport=httpx.MockTransport(answer), retries=0)


class FakeModel:
    model = "fake"

    def __init__(self, fail: str = "", delay: float = 0.0):
        self.fail, self.delay = fail, delay
        self.cancelled = 0

    async def complete(self, system, user, schema, max_tokens):
        clusters_call = "Rarely-linked pairs" in user
        if self.fail == "all" or (self.fail == "gaps" and not clusters_call):
            raise LLMError("HTTP 401: bad key sk-do-not-show")
        if clusters_call:
            data = {"hub": "Hub", "clusters": [
                {"label": f"L{i}", "summary": "s", "topic_ids": ["T1"], "pair": i}
                for i in range(4)]}
        else:
            try:
                await asyncio.sleep(self.delay)
            except asyncio.CancelledError:
                self.cancelled += 1
                raise
            data = {"found": True, "title": "T", "gap": "Open?", "work_ids": ["P1", "P2"]}
        return LLMReply(json.dumps(data), 0.1, 0.05, 10, 5)


@pytest.fixture
def settings(tmp_path):
    return Settings(_env_file=None, retrieval_cache_dir=tmp_path, openalex_api_key="",
                    llm_model="", database_url=f"sqlite+aiosqlite:///{tmp_path.as_posix()}/t.db")


def events(response) -> list[tuple[str, dict]]:
    found = []
    for block in response.text.split("\n\n"):
        if block.startswith("event: "):
            name, data = block.split("\n", 1)
            found.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return found


def post(settings, openalex=None, model=None, interests="biochar, runoff"):
    app = create_app(settings, openalex or fake_openalex(), model or FakeModel())
    with TestClient(app) as client:
        return client.post("/v1/explorations", json={"interests": interests})


def test_events_arrive_in_order_with_clusters_before_gaps(settings):
    response = post(settings)
    assert response.headers["content-type"].startswith("text/event-stream")
    got = events(response)
    names = [name for name, _ in got]
    assert names == ["status", "papers", "status", "clusters", *["gap"] * 4, "done"]
    data = dict(got)
    assert data["papers"]["works"][0]["url"].startswith("https://journal.example/")
    assert "abstract" not in data["papers"]["works"][0]
    assert data["clusters"]["hub"] == "Hub" and len(data["clusters"]["clusters"]) == 4
    supplied = {w["id"] for w in data["papers"]["works"]}
    assert set(data["gap"]["gap"]["work_ids"]) <= supplied
    assert data["done"]["gaps"] == 4 and data["done"]["llm_calls"] == 5


@pytest.mark.parametrize("body", [{}, {"interests": ""}, {"interests": "!!!"},
                                  {"interests": "x" * 501}])
def test_bad_input_is_a_problem_response(settings, body):
    with TestClient(create_app(settings, fake_openalex(), FakeModel())) as client:
        response = client.post("/v1/explorations", json=body)
    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["detail"]


def test_missing_keys_give_503_but_health_still_answers(settings):
    with TestClient(create_app(settings)) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        response = client.post("/v1/explorations", json={"interests": "sleep"})
    assert response.status_code == 503 and "OPENALEX_API_KEY" in response.json()["detail"]


@pytest.mark.parametrize(("openalex", "model", "status"), [
    (fake_openalex(status=401), FakeModel(), 502),
    (fake_openalex(), FakeModel(fail="all"), 502),
    (fake_openalex(works=0), FakeModel(), 404),
])
def test_failures_end_the_stream_without_provider_details(settings, openalex, model, status):
    response = post(settings, openalex, model)
    name, data = events(response)[-1]
    assert name == "error" and data["status"] == status
    assert "secret" not in response.text and "sk-do-not-show" not in response.text


def test_failed_gap_calls_keep_the_clusters(settings):
    response = post(settings, model=FakeModel(fail="gaps"))
    got = events(response)
    assert [name for name, _ in got][-1] == "done" and dict(got)["done"]["gaps"] == 0
    assert dict(got)["gap"]["note"] == "Gap dropped: the model call failed."
    assert "sk-do-not-show" not in response.text


def test_leaving_early_cancels_the_model_calls(settings):
    model = FakeModel(delay=30)

    async def read_until_clusters():
        async with fake_openalex() as openalex:
            stream = explore("biochar", openalex, model, FileCache(settings.retrieval_cache_dir),
                             settings, heartbeat=0.05)
            seen_heartbeat = False
            async for event in stream:
                seen_heartbeat = seen_heartbeat or event is None
                if seen_heartbeat:
                    break
            await stream.aclose()
            await asyncio.sleep(0.05)

    asyncio.run(read_until_clusters())
    assert model.cancelled == 4
