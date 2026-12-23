"""POST /v1/explorations: run the pipeline and stream the result."""
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.pipeline.normalize import normalize_terms
from app.pipeline.orchestrator import explore
from app.schemas.api import ExplorationRequest, Problem

router = APIRouter(prefix="/v1", tags=["explorations"])

_EVENTS = """Server-sent events, in this order:

* `status`: `{"step": "retrieving" | "generating"}`
* `papers`: `{terms, from_cache, stale, warnings, works[{id, title, authors, year, doi, url}]}`
* `clusters`: `{hub, notice, clusters[{id, label, summary, topics, pair}]}`
* `gap`, once per cluster, in the order they finish: `{cluster_id, note, gap}` where `gap` is
  `null` or `{id, title, text, work_ids, topics, domain, one_sided}`
* `done`: `{model, prompt_version, gaps, seconds, tokens, llm_calls}`

`error` replaces whatever is left if the run fails: `{type, title, status, detail}`.
"""


def _problem(description: str) -> dict:
    return {"description": description,
            "content": {"application/problem+json": {"schema": Problem.model_json_schema()}}}


async def _as_sse(events: AsyncIterator) -> AsyncIterator[str]:
    async for event in events:
        if event is None:
            yield ": keep-alive\n\n"
        else:
            name, data = event
            yield f"event: {name}\ndata: {json.dumps(data)}\n\n"


@router.post(
    "/explorations",
    summary="Explore a set of interests",
    response_class=StreamingResponse,
    responses={
        200: {"description": _EVENTS, "content": {"text/event-stream": {}}},
        422: _problem("The input cannot be used"),
        503: _problem("The API is not configured"),
    },
)
async def create_exploration(body: ExplorationRequest, request: Request) -> StreamingResponse:
    try:
        normalize_terms(body.interests)  # fail before the stream starts
    except ValueError as err:
        raise HTTPException(422, str(err)) from err
    state = request.app.state
    if state.config_problem:
        raise HTTPException(503, state.config_problem)
    events = explore(body.interests, state.openalex, state.model, state.cache, state.settings)
    return StreamingResponse(
        _as_sse(events), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
