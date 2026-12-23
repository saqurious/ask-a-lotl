"""Small async client for the OpenAlex works endpoint."""
import asyncio
from dataclasses import dataclass
from typing import Self

import httpx
from opentelemetry.trace import SpanKind

from app.telemetry import tracing

FIELDS = ("id,display_name,publication_year,doi,cited_by_count,authorships,"
          "abstract_inverted_index,topics,primary_location")


class OpenAlexError(Exception):
    """A request failed and retrying will not help, or retries ran out."""


@dataclass
class SearchPage:
    results: list[dict]
    total: int
    cost_usd: float


class OpenAlexClient:
    def __init__(self, api_key: str, base_url: str = "https://api.openalex.org",
                 transport: httpx.AsyncBaseTransport | None = None,
                 retries: int = 3, backoff: float = 1.0):
        if not api_key:
            raise OpenAlexError("OPENALEX_API_KEY is not set. Add it to the .env file.")
        # The key goes in a header so that it never appears in URLs or logs.
        self._http = httpx.AsyncClient(
            base_url=base_url, transport=transport, timeout=30,
            headers={"Authorization": f"Bearer {api_key}"},
        )
        self._retries = retries
        self._backoff = backoff
        self._slots = asyncio.Semaphore(5)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc) -> None:
        await self._http.aclose()

    async def search_works(self, params: dict[str, str], per_page: int = 25) -> SearchPage:
        query = {**params, "per_page": str(per_page), "select": FIELDS}
        for attempt in range(self._retries + 1):
            wait = None
            try:
                async with self._slots:
                    with tracing.span("openalex.search", {
                        "server.address": self._http.base_url.host, "openalex.attempt": attempt + 1,
                    }, SpanKind.CLIENT) as current:
                        response = await self._http.get("/works", params=query)
                        current.set_attribute("http.response.status_code", response.status_code)
                        # Azure counts a call as failed only if the span says so.
                        current.set_attribute("openalex.status", response.status_code)
                        if response.status_code != 200:
                            tracing.set_error(current, f"HTTP {response.status_code}")
            except httpx.TransportError as err:
                problem = f"network error: {type(err).__name__}"
            else:
                if response.status_code == 200:
                    return self._page(response)
                problem = f"HTTP {response.status_code}"
                # Other error bodies can repeat the query, and this text is logged.
                if response.status_code in (401, 403, 429):
                    problem += f": {response.text[:200]}"
                if response.status_code == 429:
                    left = response.headers.get("x-ratelimit-remaining-usd")
                    if left is not None and float(left) <= 0:
                        raise OpenAlexError("Today's OpenAlex budget is used up.")
                elif response.status_code < 500:
                    raise OpenAlexError(problem)  # bad key or bad query
                wait = response.headers.get("retry-after")
            if attempt < self._retries:
                delay = float(wait) if wait and wait.isdigit() else self._backoff * 2**attempt
                await asyncio.sleep(min(delay, 30))
        raise OpenAlexError(f"gave up after {self._retries + 1} attempts ({problem})")

    @staticmethod
    def _page(response: httpx.Response) -> SearchPage:
        body = response.json()
        meta = body.get("meta", {})
        cost = response.headers.get("x-ratelimit-cost-usd", meta.get("cost_usd") or 0)
        return SearchPage(body.get("results", []), meta.get("count", 0), float(cost))
