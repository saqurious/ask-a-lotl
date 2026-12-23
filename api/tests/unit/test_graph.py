from app.pipeline.graph import MIN_WORKS, build_graph
from app.pipeline.retrieve import Work


def topic(key):
    return {"id": key, "name": f"Topic {key}", "score": 0.0,
            "subfield": f"Sub {key[0]}", "field": "Field"}


def work(n, keys, matched):
    return Work(id=f"W{n}", title=f"Paper {n}", abstract="", year=2025, doi=None,
                cited_by=0, topics=[topic(k) for k in keys], matched=[matched])


def pool():
    """Two groups of topics, A* from one term and B* from another, joined once."""
    works = [work(i, ["A1", "A2"], "biochar") for i in range(10)]
    works += [work(i, ["B1", "B2"], "runoff") for i in range(10, 20)]
    works.append(work(20, ["A1", "B1"], "biochar + runoff"))
    return works


def test_links_count_one_per_paper():
    graph = build_graph(pool())
    assert graph.edges[("A1", "A2")] == 10
    assert graph.edges[("A1", "B1")] == 1


def test_communities_and_bridges():
    graph = build_graph(pool())
    groups = sorted(sorted(c.topic_ids) for c in graph.communities)
    assert groups == [["A1", "A2"], ["B1", "B2"]]
    assert set(graph.bridges) == {"A1", "B1"}


def test_gaps_are_rare_pairs_across_terms():
    graph = build_graph(pool())
    pairs = {(g.topic_a, g.topic_b) for g in graph.gaps}
    assert pairs == {("A1", "B1"), ("A1", "B2"), ("A2", "B1"), ("A2", "B2")}
    assert all(g.spans_terms and g.spans_communities and g.together <= 1 for g in graph.gaps)
    assert graph.gaps[-1].together == 1  # the never-linked pairs rank higher


def test_pairs_too_small_to_mean_anything_are_skipped():
    works = pool() + [work(30 + i, ["C1"], "biochar") for i in range(3)]
    works += [work(40 + i, ["D1"], "runoff") for i in range(3)]
    pairs = {(g.topic_a, g.topic_b) for g in build_graph(works).gaps}
    assert ("C1", "D1") not in pairs  # 3 x 3 / 27 papers: 0.33 expected


def test_same_input_in_any_order_gives_same_result():
    first, second = build_graph(pool()), build_graph(pool()[::-1])
    assert [c.topic_ids for c in first.communities] == [c.topic_ids for c in second.communities]
    assert first.gaps == second.gaps and first.bridges == second.bridges


def test_small_pool_has_no_graph():
    graph = build_graph(pool()[: MIN_WORKS - 1])
    assert not graph.topics and not graph.gaps and graph.notice


def test_papers_without_links_do_not_fail():
    graph = build_graph([work(i, ["A1"], "biochar") for i in range(MIN_WORKS)])
    assert not graph.edges and not graph.gaps and graph.notice
