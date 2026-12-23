"""Client for any OpenAI-compatible chat endpoint."""
import time
from dataclasses import dataclass
from typing import Self

import httpx
from openai import APIConnectionError, APIError, APIStatusError, AsyncOpenAI

# Reasoning tokens count against the output limit, so leave room for them.
REASONING_HEADROOM = 4000


class LLMError(Exception):
    """The endpoint could not be used."""


@dataclass
class LLMReply:
    text: str
    seconds: float
    first_token_seconds: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    finish_reason: str = ""


class LLMClient:
    def __init__(self, base_url: str, api_key: str, model: str, reasoning_effort: str = ""):
        if not model:
            raise LLMError("LLM_MODEL is not set. Add it to the .env file.")
        self.model = model
        self._effort = reasoning_effort.strip().lower()
        self._client = AsyncOpenAI(base_url=base_url, api_key=api_key, timeout=120, max_retries=2)
        self._use_schema = True
        self._use_usage = True
        self._use_temperature = True
        self._limit_name = "max_tokens"  # newer OpenAI models want max_completion_tokens

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc) -> None:
        await self._client.close()

    async def complete(self, system: str, user: str, schema: dict, max_tokens: int) -> LLMReply:
        """Stream one reply. Adjusts the request when the server rejects part of it."""
        if self._effort not in ("", "none"):
            max_tokens += REASONING_HEADROOM
        while True:
            options: dict = {self._limit_name: max_tokens}
            if self._use_temperature:
                options["temperature"] = 0
            if self._effort:
                options["reasoning_effort"] = self._effort
            if self._use_schema:
                options["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": "reply", "schema": schema, "strict": True},
                }
            if self._use_usage:
                options["stream_options"] = {"include_usage": True}
            try:
                return await self._stream(system, user, options)
            except APIConnectionError as err:
                raise LLMError(f"Cannot reach the LLM endpoint: {err}") from err
            except APIStatusError as err:
                if err.status_code not in (400, 422) or not self._adjust(err.message, options):
                    raise LLMError(f"HTTP {err.status_code}: {err.message[:300]}") from err
            except (APIError, httpx.HTTPError) as err:  # the stream broke part way
                raise LLMError(f"The reply was interrupted: {type(err).__name__}") from err

    def _adjust(self, message: str, sent: dict) -> bool:
        """Change one thing about a rejected request. False if nothing is left to try.

        Decisions rest on what was sent, because parallel calls share these settings.
        """
        message = message.lower()
        if "max_tokens" in sent and "max_completion_tokens" in message:
            self._limit_name = "max_completion_tokens"
        elif "temperature" in sent and "temperature" in message:
            self._use_temperature = False
        elif "reasoning_effort" in sent and "reasoning" in message:
            return False  # a setting the user chose: report it rather than ignore it
        elif "stream_options" in sent:
            self._use_usage = False
        elif "response_format" in sent:
            self._use_schema = False
        else:
            return False
        return True

    async def _stream(self, system: str, user: str, options: dict) -> LLMReply:
        start = time.perf_counter()
        stream = await self._client.chat.completions.create(
            model=self.model, stream=True,
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user}],
            **options,
        )
        parts: list[str] = []
        first, usage, finish = None, None, ""
        async for chunk in stream:
            usage = chunk.usage or usage
            if not chunk.choices:
                continue
            finish = chunk.choices[0].finish_reason or finish
            content = chunk.choices[0].delta.content
            if content:
                first = first or time.perf_counter()
                parts.append(content)
        end = time.perf_counter()
        return LLMReply(
            "".join(parts), end - start, (first or end) - start,
            usage.prompt_tokens if usage else 0, usage.completion_tokens if usage else 0, finish,
        )
