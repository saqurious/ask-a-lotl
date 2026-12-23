"""Run one exploration and report it as a series of events.

Order: status, papers, status, clusters, one gap per cluster, done.
A failure at any point ends the series with an error event. This module knows
nothing about HTTP; the route turns the events into a stream.
"""
import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import asdict

from app.clients.llm import LLMError
from app.clients.openalex import OpenAlexClient, OpenAlexError
from app.config import Settings
from app.pipeline.generate import Cluster, Model, generate_map
from app.pipeline.graph import build_graph
from app.pipeline.normalize import keyword_hash
from app.pipeline.retrieve import FileCache, Work, retrieve
from app.pipeline.validate import InvalidOutput
from app.schemas.api import Problem

HEARTBEAT_SECONDS = 15.0  # keeps proxies from closing a quiet connection
log = logging.getLogger(__name__)

Event = tuple[str, dict]
Emit = Callable[[Event], None]


def paper(work: Work) -> dict:
    """What a screen needs to list and link a paper. Abstracts are left out."""
    return {"id": work.id, "title": work.title, "authors": work.authors, "year": work.year,
            "doi": work.doi, "url": work.url}


def _error(status: int, title: str, detail: str) -> Event:
    return "error", Problem(status=status, title=title, detail=detail).model_dump()


async def _run(interests: str, emit: Emit, openalex: OpenAlexClient, model: Model,
               cache: FileCache | None, settings: Settings) -> None:
    started = time.perf_counter()

    def elapsed() -> float:
        return round(time.perf_counter() - started, 2)

    emit(("status", {"step": "retrieving"}))
    pool = await retrieve(interests, openalex, cache, min_year=settings.retrieval_min_year)
    retrieval_seconds = elapsed()
    emit(("papers", {
        "terms": pool.terms, "from_cache": pool.from_cache, "stale": pool.stale,
        "warnings": ["Some searches failed, so results may be incomplete."]
        if pool.warnings else [],
        "works": [paper(w) for w in pool.works],
    }))
    for warning in pool.warnings:
        log.warning("search failed: %s", warning)
    if not any(w.topics for w in pool.works):
        emit(_error(404, "No papers found",
                    "No usable papers for these interests. Try broader terms."))
        return

    emit(("status", {"step": "generating"}))
    graph = build_graph(pool.works)
    first_content = [0.0]

    def on_clusters(hub: str, clusters: list[Cluster]) -> None:
        first_content[0] = elapsed()
        emit(("clusters", {
            "hub": hub, "notice": graph.notice,
            "clusters": [{"id": c.id, "label": c.label, "summary": c.summary,
                          "topics": c.topics, "pair": c.pair} for c in clusters],
        }))

    def on_gap(cluster: Cluster) -> None:
        emit(("gap", {"cluster_id": cluster.id, "note": cluster.note,
                      "gap": asdict(cluster.gap) if cluster.gap else None}))

    result = await generate_map(
        model, pool.terms, pool.works, graph, settings.llm_context_tokens,
        settings.llm_max_parallel, on_clusters=on_clusters, on_gap=on_gap,
    )
    summary = {
        "model": result.model, "prompt_version": result.prompt_version,
        "gaps": sum(1 for c in result.clusters if c.gap),
        "seconds": {"retrieval": retrieval_seconds, "first_content": first_content[0],
                    "total": elapsed()},
        "tokens": {"input": result.prompt_tokens, "output": result.completion_tokens},
        "llm_calls": result.calls,
    }
    # The hash, not the terms: what a user types is not written to the log.
    log.info("exploration %s: %s gaps, %s", keyword_hash(pool.terms), summary["gaps"],
             {**summary["seconds"], **summary["tokens"]})
    emit(("done", summary))


async def _guarded(interests: str, emit: Emit, *args) -> None:
    """Always finish with done or error, so the reader never waits for nothing."""
    try:
        await _run(interests, emit, *args)
    except OpenAlexError as err:
        log.error("retrieval failed: %s", err)
        emit(_error(502, "Literature search failed",
                    "OpenAlex could not be searched. Try again later."))
    except LLMError as err:
        log.error("model call failed: %s", err)
        emit(_error(502, "Language model unavailable",
                    "The language model could not be used. The API log has the reason."))
    except InvalidOutput as err:
        log.error("model reply rejected: %s", err)
        detail = "The model's reply could not be used. Try again."
        if "cut off" in str(err):
            detail = ("The model's reply was cut off. A reasoning model can use up the output "
                      "limit before it answers: set LLM_REASONING_EFFORT=none in .env.")
        emit(_error(502, "Unusable model reply", detail))
    except Exception:
        log.exception("exploration failed")
        emit(_error(500, "Internal error", "Something went wrong. The API log has the details."))


async def explore(interests: str, openalex: OpenAlexClient, model: Model,
                  cache: FileCache | None, settings: Settings,
                  heartbeat: float = HEARTBEAT_SECONDS) -> AsyncIterator[Event | None]:
    """Yield events as they happen, and None when nothing has happened for a while."""
    queue: asyncio.Queue[Event] = asyncio.Queue()
    task = asyncio.create_task(
        _guarded(interests, queue.put_nowait, openalex, model, cache, settings))
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), heartbeat)
            except TimeoutError:
                yield None
                continue
            yield event
            if event[0] in ("done", "error"):
                return
    finally:
        task.cancel()  # if the reader has gone, stop paying for model calls
