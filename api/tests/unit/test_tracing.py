"""Spans are recorded for each step, and none of them holds what the user typed."""
import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from app.clients.llm import LLMError
from app.clients.openalex import OpenAlexClient
from app.config import Settings
from app.main import create_app
from app.pipeline.orchestrator import explore as run_pipeline
from app.pipeline.retrieve import FileCache
from app.telemetry import tracing
from tests.integration.test_api import FakeModel, raw_work

SECRET_TERM = "zebrafish"


@pytest.fixture
def spans(monkeypatch):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(tracing, "_tracer", provider.get_tracer("test"))
    return exporter


def explore(tmp_path, model):
    openalex = OpenAlexClient("key", retries=0, transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"results": [raw_work(n) for n in range(20)]})))
    settings = Settings(_env_file=None, retrieval_cache_dir=tmp_path,
                        applicationinsights_connection_string="")
    with TestClient(create_app(settings, openalex, model)) as client:
        client.post("/v1/explorations", json={"interests": f"{SECRET_TERM}, runoff"})


def everything_recorded(exporter) -> str:
    return json.dumps([json.loads(s.to_json()) for s in exporter.get_finished_spans()])


def test_each_step_and_model_call_has_a_span(tmp_path, spans):
    explore(tmp_path, FakeModel())
    found = [s.name for s in spans.get_finished_spans()]
    for name in ("exploration", "retrieve", "build_graph", "generate", "llm.clusters"):
        assert found.count(name) == 1, name
    assert found.count("llm.gap") == 4 and found.count("openalex.search") == 3
    call = next(s for s in spans.get_finished_spans() if s.name == "llm.gap")
    assert call.attributes["gen_ai.usage.input_tokens"] == 10
    assert SECRET_TERM not in everything_recorded(spans)


def test_a_failed_run_is_marked_without_the_message(tmp_path, spans):
    class Broken(FakeModel):
        async def complete(self, *args):
            raise LLMError(f"provider said {SECRET_TERM}")

    explore(tmp_path, Broken())
    root = next(s for s in spans.get_finished_spans() if s.name == "exploration")
    assert root.status.status_code == StatusCode.ERROR
    assert SECRET_TERM not in everything_recorded(spans)


def test_failed_search_logs_no_terms(tmp_path, caplog):
    def refuse(request: httpx.Request) -> httpx.Response:
        # A server that repeats the query in its error, as a bad-query reply can.
        return httpx.Response(400, text=f"bad query {request.url.params['filter']}")

    async def run():
        transport = httpx.MockTransport(refuse)
        async with OpenAlexClient("key", transport=transport, backoff=0) as client:
            return [e async for e in run_pipeline("zebrafish, sleep", client, FakeModel(),
                                                  FileCache(tmp_path), Settings(_env_file=None))]

    events = asyncio.run(run())
    assert events[-1][0] == "error"
    assert "retrieval failed: HTTP 400" in caplog.text
    assert "zebrafish" not in caplog.text


def test_refused_search_is_recorded_as_a_failed_call(tmp_path, spans):
    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(401, text="bad key"))
        async with OpenAlexClient("key", transport=transport, backoff=0) as client:
            return [e async for e in run_pipeline("zebrafish", client, FakeModel(),
                                                  FileCache(tmp_path), Settings(_env_file=None))]

    asyncio.run(run())
    search = next(s for s in spans.get_finished_spans() if s.name == "openalex.search")
    assert search.status.status_code is StatusCode.ERROR
    assert search.attributes["openalex.status"] == 401
