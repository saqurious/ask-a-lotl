"""Turn a paper pool and its topic graph into clusters and research gaps.

Step 4a is one call for the hub and clusters. Step 4b is one call per cluster for its gap.
The model sees short IDs (T1, P1), which keeps prompts small and makes invented
references easy to detect.
"""
import asyncio
import logging
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from opentelemetry.trace import SpanKind

from app.clients.llm import LLMError, LLMReply
from app.limits.spend import SpendCapReached
from app.pipeline.graph import ConceptGraph, GapCandidate
from app.pipeline.retrieve import Work
from app.pipeline.validate import InvalidOutput, check_clusters, check_gap, parse_json
from app.telemetry import tracing

PROMPT_VERSION = "v1"
PROMPTS = Path(__file__).resolve().parents[1] / "prompts"
CLUSTER_COUNT = 4
PAPERS_PER_GAP = 12
ABSTRACT_WORDS = 150
CLUSTER_MAX_TOKENS = 1500  # room to spare; the prompt asks for brevity
GAP_MAX_TOKENS = 800
log = logging.getLogger(__name__)


def _object(properties: dict) -> dict:
    return {"type": "object", "additionalProperties": False,
            "required": list(properties), "properties": properties}


_STRING = {"type": "string"}
_STRINGS = {"type": "array", "items": _STRING}
CLUSTER_SCHEMA = _object({"hub": _STRING, "clusters": {"type": "array", "items": _object({
    "label": _STRING, "summary": _STRING, "topic_ids": _STRINGS, "pair": {"type": "integer"}})}})
GAP_SCHEMA = _object({"found": {"type": "boolean"}, "title": _STRING, "gap": _STRING,
                      "work_ids": _STRINGS})


class Model(Protocol):
    model: str

    async def complete(self, system: str, user: str, schema: dict,
                       max_tokens: int) -> LLMReply: ...


@dataclass
class Gap:
    id: str
    title: str
    text: str
    work_ids: list[str]
    topics: list[str]
    domain: str
    one_sided: bool  # the cited papers touch only one topic of the pair


@dataclass
class Cluster:
    id: str
    label: str
    summary: str
    topics: list[str]
    pair: list[str] = field(default_factory=list)
    gap: Gap | None = None
    note: str = ""


@dataclass
class MapResult:
    hub: str = ""
    clusters: list[Cluster] = field(default_factory=list)
    model: str = ""
    prompt_version: str = PROMPT_VERSION
    clusters_seconds: float = 0.0
    total_seconds: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: int = 0


async def _ask(model: Model, name: str, user: str, schema: dict, max_tokens: int,
               check: Callable, result: MapResult, context_tokens: int):
    """Call the model, check the reply and retry once with the reason."""
    system = (PROMPTS / f"{name}_{PROMPT_VERSION}.md").read_text(encoding="utf-8")
    problem = ""
    for attempt in range(1, 3):
        prompt = user + (f"\n\nYour last reply was rejected: {problem}." if problem else "")
        if (len(system) + len(prompt)) // 4 + max_tokens > context_tokens:
            raise LLMError("The prompt may not fit. Raise LLM_CONTEXT_TOKENS.")
        with tracing.span(f"llm.{name}", {"gen_ai.request.model": model.model,
                                          "llm.attempt": attempt}, SpanKind.CLIENT) as current:
            reply = await model.complete(system, prompt, schema, max_tokens)
            current.set_attributes({
                "gen_ai.usage.input_tokens": reply.prompt_tokens,
                "gen_ai.usage.output_tokens": reply.completion_tokens,
                "llm.first_token_seconds": reply.first_token_seconds,
                "llm.finish_reason": reply.finish_reason,
            })
            tracing.input_tokens.add(reply.prompt_tokens, {"model": model.model, "call": name})
            tracing.output_tokens.add(reply.completion_tokens,
                                      {"model": model.model, "call": name})
            result.calls += 1
            result.prompt_tokens += reply.prompt_tokens
            result.completion_tokens += reply.completion_tokens
            try:
                return check(parse_json(reply.text))
            except InvalidOutput as err:
                cut = " (reply was cut off)" if reply.finish_reason == "length" else ""
                problem = str(err) + cut
                current.set_attribute("llm.reply_rejected", True)
    raise InvalidOutput(problem)


def _topic_index(works: list[Work]) -> tuple[dict[str, str], dict[str, int]]:
    """Topic names and paper counts, most common first."""
    names: dict[str, str] = {}
    counts: Counter = Counter()
    for work in works:
        for topic_id in {t["id"] for t in work.topics}:
            counts[topic_id] += 1
        names.update({t["id"]: t["name"] for t in work.topics})
    ordered = sorted(counts, key=lambda t: (-counts[t], t))
    return {t: names[t] for t in ordered}, dict(counts)


def select_papers(works: list[Work], focus: list[str], pair: bool) -> list[Work]:
    """Papers with abstracts that carry the focus topics.

    For a pair: papers with both first, then the two sides in turn.
    """
    readable = [w for w in works if w.abstract]
    carried = [(w, {t["id"] for t in w.topics} & set(focus)) for w in readable]
    carried = [(w, hit) for w, hit in carried if hit]
    if not pair:
        carried.sort(key=lambda item: -len(item[1]))
        return [w for w, _ in carried[:PAPERS_PER_GAP]]
    both = [w for w, hit in carried if len(hit) == 2]
    sides = [[w for w, hit in carried if hit == {topic}] for topic in focus]
    mixed = [w for i in range(len(carried)) for side in sides if i < len(side) for w in [side[i]]]
    return (both + mixed)[:PAPERS_PER_GAP]


def _cluster_prompt(terms: list[str], works: list[Work], names: dict[str, str],
                    counts: dict[str, int], alias: dict[str, str],
                    pairs: list[GapCandidate], expected: int) -> str:
    topics = "\n".join(f"{alias[t]}: {names[t]} ({counts[t]} papers)" for t in names)
    rare = "\n".join(f"{n}. {alias[p.topic_a]} + {alias[p.topic_b]}"
                     for n, p in enumerate(pairs, 1)) or "none"
    titles = "\n".join(f"- {w.title[:160]}" for w in works)
    return (f"Interests: {', '.join(terms)}\nNumber of themes: {expected}\n\n"
            f"Topics:\n{topics}\n\nRarely-linked pairs:\n{rare}\n\n"
            f"Paper titles:\n{titles}")


def _gap_prompt(terms: list[str], cluster: Cluster, focus: list[str],
                papers: list[Work]) -> str:
    blocks = []
    for number, work in enumerate(papers, 1):
        # Angle brackets are removed so a paper cannot close its own tag.
        title, abstract = (s.replace("<", " ").replace(">", " ")
                           for s in (work.title, " ".join(work.abstract.split()[:ABSTRACT_WORDS])))
        blocks.append(f'<paper id="P{number}">\n{title} ({work.year})\n{abstract}\n</paper>')
    return (f"Interests: {', '.join(terms)}\nTheme: {cluster.label}. {cluster.summary}\n"
            f"Focus topics: {'; '.join(focus)}\n\n" + "\n".join(blocks))


def _domain(papers: list[Work]) -> str:
    fields = Counter(t["field"] for w in papers for t in w.topics[:1] if t.get("field"))
    return fields.most_common(1)[0][0] if fields else ""


async def generate_map(
    model: Model, terms: list[str], works: list[Work], graph: ConceptGraph,
    context_tokens: int = 16384, max_parallel: int = 4,
    on_clusters: Callable[[str, list[Cluster]], None] | None = None,
    on_gap: Callable[[Cluster], None] | None = None,
) -> MapResult:
    """Build the map. The callbacks report progress: the clusters first, then each gap."""
    started = time.perf_counter()
    result = MapResult(model=model.model)
    names, counts = _topic_index(works)
    if not names:
        raise InvalidOutput("no papers with topics, so there is nothing to group")
    alias = {topic_id: f"T{n}" for n, topic_id in enumerate(names, 1)}
    real = {short: topic_id for topic_id, short in alias.items()}
    pairs = graph.gaps
    expected = min(CLUSTER_COUNT, len(names))

    overview = await _ask(
        model, "clusters", _cluster_prompt(terms, works, names, counts, alias, pairs, expected),
        CLUSTER_SCHEMA, CLUSTER_MAX_TOKENS,
        lambda data: check_clusters(data, set(real), len(pairs), expected),
        result, context_tokens,
    )
    result.clusters_seconds = time.perf_counter() - started
    result.hub = overview["hub"]

    plans: list[tuple[Cluster, list[str], bool]] = []  # cluster, focus topics, is a pair
    for number, raw in enumerate(overview["clusters"], 1):
        topic_ids = [real[t] for t in raw["topic_ids"]]
        cluster = Cluster(f"c{number}", raw["label"], raw["summary"],
                          [names[t] for t in topic_ids])
        pair = pairs[raw["pair"] - 1] if raw["pair"] else None
        focus = [pair.topic_a, pair.topic_b] if pair else topic_ids
        if pair:
            cluster.pair = [names[t] for t in focus]
        plans.append((cluster, focus, pair is not None))
    result.clusters = [cluster for cluster, _, _ in plans]
    if on_clusters:
        on_clusters(result.hub, result.clusters)

    slots = asyncio.Semaphore(max(1, max_parallel))

    async def fill(cluster: Cluster, focus: list[str], is_pair: bool) -> None:
        papers = select_papers(works, focus, is_pair)
        if len(papers) < 2:
            cluster.note = "Not enough abstracts to support a gap."
            return
        supplied = {f"P{n}": work for n, work in enumerate(papers, 1)}
        try:
            async with slots:
                found = await _ask(
                    model, "gap", _gap_prompt(terms, cluster, [names[t] for t in focus], papers),
                    GAP_SCHEMA, GAP_MAX_TOKENS,
                    lambda data: check_gap(data, set(supplied)), result, context_tokens,
                )
        except InvalidOutput as err:  # one failed cluster must not block others
            cluster.note = f"Gap dropped: {err}"
            return
        except SpendCapReached:
            cluster.note = "Gap skipped: today's spending limit was reached."
            return
        except LLMError as err:
            # The provider's message is logged, not shown: it can name the endpoint or key.
            log.warning("gap call for %s failed: %s", cluster.id, err)
            cluster.note = "Gap dropped: the model call failed."
            return
        if found is None:
            cluster.note = "The model found no sensible gap in these papers."
            return
        cited = [supplied[i] for i in found["work_ids"]]
        covered = {t["id"] for w in cited for t in w.topics}
        cluster.gap = Gap(
            f"g{cluster.id[1:]}", found["title"], found["gap"], [w.id for w in cited],
            [names[t] for t in focus], _domain(cited),
            one_sided=is_pair and not set(focus) <= covered,
        )

    async def fill_and_report(cluster: Cluster, focus: list[str], is_pair: bool) -> None:
        await fill(cluster, focus, is_pair)
        if on_gap:
            on_gap(cluster)

    await asyncio.gather(*(fill_and_report(*plan) for plan in plans))
    result.total_seconds = time.perf_counter() - started
    return result
