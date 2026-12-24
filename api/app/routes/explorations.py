"""Generate explorations (streamed), and read, save and delete the stored ones."""
import json
import logging
import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

from app.auth.current_user import UserId, database
from app.clients.keyvault import KeyVaultError
from app.clients.llm import LLMError
from app.clients.openalex import OpenAlexError
from app.db import repository
from app.limits.spend import LIMIT_MESSAGE, Ledger, MeteredModel
from app.pipeline.generate import PROMPT_VERSION
from app.pipeline.normalize import keyword_hash, normalize_terms
from app.pipeline.orchestrator import explore
from app.pipeline.persist import MapRecorder
from app.schemas.api import (
    ExplorationOut,
    ExplorationRequest,
    Problem,
    RegenerateRequest,
    SaveRequest,
    TitleChange,
)

router = APIRouter(prefix="/v1", tags=["explorations"])
log = logging.getLogger(__name__)

_EVENTS = """Server-sent events, in this order:

* `status`: `{"step": "retrieving" | "generating"}`
* `papers`: `{terms, from_cache, stale, warnings, works[{id, title, authors, year, doi, url}]}`
* `clusters`: `{hub, notice, clusters[{id, label, summary, topics, pair}]}`
* `gap`, once per cluster, in the order they finish: `{cluster_id, note, gap}` where `gap` is
  `null` or `{id, title, text, work_ids, topics, domain, one_sided}`
* `done`: `{model, prompt_version, gaps, seconds, tokens, llm_calls, exploration_id,
  version_id}`. The two IDs are missing if the map could not be stored.

`error` replaces whatever is left if the run fails: `{type, title, status, detail}`.
"""


def _problem(description: str) -> dict:
    return {"description": description,
            "content": {"application/problem+json": {"schema": Problem.model_json_schema()}}}


async def _stored(events: AsyncIterator, store) -> AsyncIterator:
    """Store the map when it is finished, and add its IDs to the last event."""
    recorder = MapRecorder()
    async for event in events:
        if event is not None:
            name, data = event
            recorder.feed(name, data)
            if name == "done":
                try:
                    event = name, {**data, **await store(recorder.snapshot, data)}
                except Exception:
                    log.exception("could not store the map")
        yield event


async def _as_sse(events: AsyncIterator) -> AsyncIterator[str]:
    async for event in events:
        if event is None:
            yield ": keep-alive\n\n"
        else:
            name, data = event
            yield f"event: {name}\ndata: {json.dumps(data)}\n\n"


async def _generate(request: Request, interests: str, user_id: uuid.UUID,
                    exploration_id: uuid.UUID | None) -> Response:
    try:
        normalize_terms(interests)  # fail before the stream starts
    except ValueError as err:
        raise HTTPException(422, str(err)) from err
    db = await database(request)
    try:
        settings, openalex, model = await request.app.state.runtime.clients(db)
    except (LLMError, OpenAlexError, KeyVaultError) as err:
        log.error("not configured: %s", err)
        raise HTTPException(503, str(err)) from err
    ledger = Ledger(db, settings.daily_spend_cap_usd, settings.llm_input_usd_per_mtok,
                    settings.llm_output_usd_per_mtok)
    if await ledger.capped():  # before paying for a literature search
        body = Problem(status=429, title="Daily limit reached", detail=LIMIT_MESSAGE)
        return JSONResponse(body.model_dump(), 429, media_type="application/problem+json")

    async def store(snapshot: dict, done: dict) -> dict:
        return await repository.store_map(
            db, user_id, exploration_id, snapshot, keyword_hash(snapshot["terms"]),
            done["model"], done.get("prompt_version", PROMPT_VERSION))

    events = explore(interests, openalex, MeteredModel(model, ledger), request.app.state.cache,
                     settings)
    return StreamingResponse(
        _as_sse(_stored(events, store)), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


_STREAM = {
    "response_class": StreamingResponse,
    "responses": {
        200: {"description": _EVENTS, "content": {"text/event-stream": {}}},
        422: _problem("The input cannot be used"),
        429: _problem("The daily spending limit is reached"),
        503: _problem("The API is not configured"),
    },
}


@router.post("/explorations", summary="Explore a set of interests", **_STREAM)
async def create_exploration(body: ExplorationRequest, request: Request,
                             user_id: UserId) -> Response:
    return await _generate(request, body.interests, user_id, None)


@router.post("/explorations/{exploration_id}/regenerate",
             summary="Generate a new version of an exploration", **_STREAM)
async def regenerate(exploration_id: uuid.UUID, body: RegenerateRequest, request: Request,
                     user_id: UserId) -> Response:
    terms = await repository.seed_terms(await database(request), user_id, exploration_id)
    return await _generate(request, body.interests or ", ".join(terms), user_id, exploration_id)


@router.get("/explorations", summary="List saved explorations")
async def list_explorations(request: Request, user_id: UserId) -> list[ExplorationOut]:
    return await repository.list_saved(await database(request), user_id)


@router.get("/explorations/{exploration_id}", summary="Load an exploration")
async def get_exploration(exploration_id: uuid.UUID, request: Request,
                          user_id: UserId) -> ExplorationOut:
    return await repository.get_exploration(await database(request), user_id, exploration_id)


@router.patch("/explorations/{exploration_id}", summary="Rename")
async def rename(exploration_id: uuid.UUID, body: TitleChange, request: Request,
                 user_id: UserId) -> ExplorationOut:
    return await repository.change_exploration(
        await database(request), user_id, exploration_id, title=body.title)


@router.post("/explorations/{exploration_id}/save", summary="Mark a draft as saved")
async def save(exploration_id: uuid.UUID, body: SaveRequest, request: Request,
               user_id: UserId) -> ExplorationOut:
    return await repository.change_exploration(
        await database(request), user_id, exploration_id, title=body.title, save=True)


@router.delete("/explorations/{exploration_id}", status_code=204, summary="Delete for good")
async def delete_exploration(exploration_id: uuid.UUID, request: Request,
                             user_id: UserId) -> None:
    await repository.delete_exploration(await database(request), user_id, exploration_id)
