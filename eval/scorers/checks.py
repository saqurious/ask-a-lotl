"""Automatic checks on one map: free, repeatable and the same for every model."""
import re
from itertools import combinations

# The limits the gap prompt asks for (app/prompts/gap_v1.md).
TITLE_WORDS = 8
GAP_WORDS = 45
SIMILAR_WORDING = 0.4  # share of meaningful words two gaps have in common
_COMMON = set("""a an and are as at be by can could do does for from how in into is it its of on
or should that the their them these this those through to what when which while with would
and/or between may might under using use used""".split())  # noqa: SIM905


def words_of(text: str) -> set[str]:
    return set(re.findall(r"[a-z][a-z-]+", text.lower())) - _COMMON


def overlap(a: set, b: set) -> float:
    """Shared share of two sets, 0 to 1."""
    return len(a & b) / len(a | b) if a | b else 0.0


def follows_format(gap: dict) -> bool:
    """A short title, and at most 45 words that ask a question."""
    return (len(gap["title"].split()) <= TITLE_WORDS
            and len(gap["text"].split()) <= GAP_WORDS and "?" in gap["text"])


def repeats(gaps: list[dict]) -> set[str]:
    """IDs of gaps that say what an earlier one already said.

    Either the wording is close, or both rest on exactly the same papers.
    """
    found = set()
    for first, second in combinations(gaps, 2):
        same_papers = set(first["work_ids"]) == set(second["work_ids"])
        wording = overlap(words_of(f"{first['title']} {first['text']}"),
                          words_of(f"{second['title']} {second['text']}"))
        if same_papers or wording >= SIMILAR_WORDING:
            found.add(second["id"])
    return found


def check_map(result: dict, works: dict[str, dict]) -> tuple[dict, list[dict]]:
    """Facts about one map, and one row for each of its gaps.

    `works` are the papers the map was made from, by ID. It may be empty for an old run
    whose papers are no longer kept: what needs them is then left out.
    """
    gaps = [c["gap"] for c in result["clusters"] if c.get("gap")]
    again = repeats(gaps)
    rows = []
    for gap in gaps:
        cited = [works[i] for i in gap["work_ids"] if i in works]
        rows.append({
            "id": gap["id"], "title": gap["title"], "text": gap["text"],
            "work_ids": gap["work_ids"],
            "repeats_another": gap["id"] in again,
            "one_sided": bool(gap.get("one_sided")),
            "follows_format": follows_format(gap),
            "invalid_citations": sum(i not in works for i in gap["work_ids"]) if works else None,
            "without_doi": sum(not w.get("doi") for w in cited),
            "cited_years": [w["year"] for w in cited if w.get("year")],
            "cited_found": len(cited),
        })
    return {"clusters": len(result["clusters"]), "gaps": len(gaps)}, rows
