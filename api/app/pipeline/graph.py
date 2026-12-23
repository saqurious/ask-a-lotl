"""Build a topic graph from a paper pool and pick candidate research gaps.

Nodes are OpenAlex topics. Two topics are linked when a paper has both, and
each shared paper counts as 1. No model calls are made.
"""
import random
from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations

import igraph as ig

from app.pipeline.retrieve import Work

MIN_WORKS = 15  # below this, skip the graph
MIN_TOPIC_WORKS = 3  # a "major" topic is on at least this many papers
MAX_TOGETHER = 1  # a "rare" pair shares at most this many papers
MIN_EXPECTED = 1.0  # below this, never meeting is unremarkable
MAX_GAPS = 8
MAX_GAPS_PER_TOPIC = 2
SEED = 7  # same pool, same communities


@dataclass
class Topic:
    id: str
    name: str
    subfield: str
    field_name: str
    work_ids: list[str] = field(default_factory=list)
    lead_term: str | None = None  # the search term most of its papers came from
    community: int = -1
    betweenness: float = 0.0


@dataclass
class Community:
    id: int
    label: str
    topic_ids: list[str]
    work_count: int


@dataclass
class GapCandidate:
    topic_a: str
    topic_b: str
    together: int  # papers that have both topics
    expected: float  # papers expected to have both if the topics were unrelated
    spans_terms: bool
    spans_communities: bool


@dataclass
class ConceptGraph:
    topics: dict[str, Topic] = field(default_factory=dict)
    edges: dict[tuple[str, str], int] = field(default_factory=dict)
    communities: list[Community] = field(default_factory=list)
    bridges: list[str] = field(default_factory=list)
    gaps: list[GapCandidate] = field(default_factory=list)
    work_count: int = 0
    notice: str = ""


def build_graph(works: list[Work]) -> ConceptGraph:
    usable = [w for w in works if w.topics]
    graph = ConceptGraph(work_count=len(usable))
    if len(usable) < MIN_WORKS:
        graph.notice = f"Only {len(usable)} papers with topics, so no graph was built."
        return graph

    _count_topics_and_links(graph, usable)
    _find_communities_and_bridges(graph)
    graph.gaps = _find_gaps(graph)
    if not graph.gaps:
        graph.notice = "No pair of major topics is rare enough to suggest a gap."
    return graph


def _count_topics_and_links(graph: ConceptGraph, works: list[Work]) -> None:
    term_hits: dict[str, Counter] = {}
    links: Counter = Counter()
    for work in works:
        # "a + b" means a pair search found the paper, so it counts for both terms.
        terms = {term for label in work.matched for term in label.split(" + ")}
        ids = []
        for raw in work.topics:
            if raw["id"] in ids:
                continue
            ids.append(raw["id"])
            topic = graph.topics.setdefault(
                raw["id"], Topic(raw["id"], raw["name"], raw["subfield"], raw["field"])
            )
            topic.work_ids.append(work.id)
            term_hits.setdefault(raw["id"], Counter()).update(terms)
        links.update(combinations(sorted(ids), 2))
    graph.edges = dict(sorted(links.items()))

    for topic_id, hits in term_hits.items():
        top = hits.most_common(2)
        if top and (len(top) == 1 or top[0][1] > top[1][1]):
            graph.topics[topic_id].lead_term = top[0][0]


def _find_communities_and_bridges(graph: ConceptGraph) -> None:
    ids = sorted(graph.topics)
    index = {topic_id: i for i, topic_id in enumerate(ids)}
    network = ig.Graph(n=len(ids), edges=[(index[a], index[b]) for a, b in graph.edges])
    weights = list(graph.edges.values())

    ig.set_random_number_generator(random.Random(SEED))
    partition = network.community_leiden(
        objective_function="modularity", weights=weights or None, n_iterations=-1
    )
    # igraph reads weights as distances here, so stronger links are shorter.
    between = network.betweenness(weights=[1 / w for w in weights] or None)

    # Number communities by size in papers, largest first.
    groups = []
    for members in partition:
        topic_ids = sorted((ids[i] for i in members),
                           key=lambda t: (-len(graph.topics[t].work_ids), t))
        work_ids = {w for t in topic_ids for w in graph.topics[t].work_ids}
        groups.append((len(work_ids), topic_ids))
    groups.sort(key=lambda g: (-g[0], g[1]))

    for number, (work_count, topic_ids) in enumerate(groups):
        for topic_id in topic_ids:
            graph.topics[topic_id].community = number
            graph.topics[topic_id].betweenness = between[index[topic_id]]
        # Named after its largest topic. Subfield names repeat between communities.
        label = graph.topics[topic_ids[0]].name
        graph.communities.append(Community(number, label, topic_ids, work_count))

    # A bridge links two or more communities.
    reached: dict[str, set[int]] = {t: {graph.topics[t].community} for t in ids}
    for a, b in graph.edges:
        reached[a].add(graph.topics[b].community)
        reached[b].add(graph.topics[a].community)
    bridges = [t for t in ids if len(reached[t]) > 1 and graph.topics[t].betweenness > 0]
    graph.bridges = sorted(bridges, key=lambda t: (-graph.topics[t].betweenness, t))[:5]


def _find_gaps(graph: ConceptGraph) -> list[GapCandidate]:
    major = sorted(t.id for t in graph.topics.values() if len(t.work_ids) >= MIN_TOPIC_WORKS)
    pairs = []
    for a, b in combinations(major, 2):
        together = graph.edges.get((a, b), 0)
        if together > MAX_TOGETHER:
            continue
        first, second = graph.topics[a], graph.topics[b]
        expected = len(first.work_ids) * len(second.work_ids) / graph.work_count
        if expected < MIN_EXPECTED:
            continue
        spans_terms = bool(first.lead_term and second.lead_term
                           and first.lead_term != second.lead_term)
        pairs.append(GapCandidate(a, b, together, round(expected, 2), spans_terms,
                                  first.community != second.community))

    # Pairs that cross your interests come first, then pairs across communities,
    # then those that fall furthest short of what their size would suggest.
    pairs.sort(key=lambda g: (not g.spans_terms, not g.spans_communities,
                              round(g.together - g.expected, 2), g.together,
                              g.topic_a, g.topic_b))
    chosen: list[GapCandidate] = []
    used: Counter = Counter()
    for pair in pairs:
        if max(used[pair.topic_a], used[pair.topic_b]) < MAX_GAPS_PER_TOPIC:
            chosen.append(pair)
            used.update((pair.topic_a, pair.topic_b))
        if len(chosen) == MAX_GAPS:
            break
    return chosen
