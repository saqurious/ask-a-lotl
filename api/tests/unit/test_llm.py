"""The model client against a fake endpoint that is as strict as a reasoning model."""
import asyncio
import json

import httpx
import pytest
from openai import AsyncOpenAI

from app.clients.llm import REASONING_HEADROOM, LLMClient, LLMError


def client_for(handler, effort: str = "") -> LLMClient:
    client = LLMClient("http://fake/v1", "key", "m", effort)
    client._client = AsyncOpenAI(
        base_url="http://fake/v1", api_key="key", max_retries=0,
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    return client


def reply() -> httpx.Response:
    chunk = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m",
             "choices": [{"index": 0, "delta": {"content": "{}"}, "finish_reason": "stop"}]}
    return httpx.Response(200, headers={"content-type": "text/event-stream"},
                          text=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n")


def rejected(message: str) -> httpx.Response:
    return httpx.Response(400, json={"error": {"message": message}})


def ask(client: LLMClient, times: int = 1):
    async def run():
        return await asyncio.gather(
            *(client.complete("s", "u", {"type": "object"}, 800) for _ in range(times)))

    return asyncio.run(run())


def test_adapts_to_a_server_that_rejects_old_parameters():
    seen = []

    def handler(request):
        body = json.loads(request.content)
        seen.append(body)
        if "max_tokens" in body:
            return rejected("Unsupported parameter: 'max_tokens'. Use 'max_completion_tokens'.")
        if "temperature" in body:
            return rejected("Unsupported value: 'temperature' does not support 0.")
        return reply()

    assert [r.text for r in ask(client_for(handler), times=4)] == ["{}"] * 4
    last = seen[-1]
    assert last["max_completion_tokens"] == 800 and "temperature" not in last
    assert "response_format" in last and "stream_options" in last  # nothing else was dropped


@pytest.mark.parametrize(("effort", "limit"), [
    ("", 800), ("none", 800), ("low", 800 + REASONING_HEADROOM)])
def test_reasoning_effort_is_sent_and_gets_room(effort, limit):
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return reply()

    ask(client_for(handler, effort))
    assert seen[0]["max_tokens"] == limit
    assert seen[0].get("reasoning_effort") == (effort or None)


def test_a_rejected_effort_is_reported():
    client = client_for(lambda request: rejected("Unsupported reasoning_effort."), "minimal")
    with pytest.raises(LLMError, match="reasoning_effort"):
        ask(client)
