"""Retrieve a pool of papers: search each term and each pair, then merge."""
import asyncio
import json
import time
from dataclasses import asdict, dataclass, field
from itertools import combinations, zip_longest
from pathlib import Path
from urllib.parse import urlsplit

from app.clients.openalex import OpenAlexClient, OpenAlexError
from app.pipeline.normalize import keyword_hash, normalize_terms

POOL_SIZE = 60
CACHE_TTL_SECONDS = 7 * 24 * 3600
CACHE_VERSION = "v4"  # change this when queries or merging change
# Archives where anyone can upload without peer review.
EXCLUDED_DOI_PREFIXES = ("https://doi.org/10.5281/",  # Zenodo
                         "https://doi.org/10.6084/")  # figshare
EXCLUDED_HOSTS = ("zenodo.org", "figshare.com")  # for records without such a DOI


@dataclass
class Work:
    id: str
    title: str
    abstract: str
    year: int | None
    doi: str | None
    cited_by: int
    topics: list[dict]
    authors: list[str] = field(default_factory=list)  # in the order on the paper
    matched: list[str] = field(default_factory=list)  # queries that found it
    url: str = ""  # where a reader can find the paper


@dataclass
class Pool:
    terms: list[str]
    works: list[Work]
    cost_usd: float = 0.0
    from_cache: bool = False
    stale: bool = False
    warnings: list[str] = field(default_factory=list)


def rebuild_abstract(index: dict[str, list[int]] | None) -> str:
    """OpenAlex sends abstracts as word -> positions."""
    if not index:
        return ""
    words = sorted((pos, word) for word, positions in index.items() for pos in positions)
    return " ".join(word for _, word in words)


def paper_url(raw: dict) -> str:
    """The page of the copy closest to the published one, else the DOI, else nothing.

    Only web addresses are accepted, because this becomes a link on screen.
    """
    location = raw.get("primary_location") or {}
    for url in (location.get("landing_page_url"), raw.get("doi")):
        if url and url.lower().startswith(("https://", "http://")):
            return url
    return ""


def is_excluded(work: Work) -> bool:
    """No page to send a reader to, or an open-upload archive."""
    if not work.url or (work.doi or "").lower().startswith(EXCLUDED_DOI_PREFIXES):
        return True
    host = urlsplit(work.url).hostname or ""
    return any(host == name or host.endswith(f".{name}") for name in EXCLUDED_HOSTS)


def parse_work(raw: dict) -> Work:
    topics = [
        {"id": t["id"].rsplit("/", 1)[-1], "name": t.get("display_name", ""),
         "score": t.get("score", 0),
         "subfield": (t.get("subfield") or {}).get("display_name", ""),
         "field": (t.get("field") or {}).get("display_name", "")}
        for t in raw.get("topics") or []
    ]
    return Work(
        id=raw["id"].rsplit("/", 1)[-1], title=raw.get("display_name") or "",
        abstract=rebuild_abstract(raw.get("abstract_inverted_index")),
        year=raw.get("publication_year"), doi=raw.get("doi"),
        cited_by=raw.get("cited_by_count") or 0, topics=topics,
        authors=[name for a in raw.get("authorships") or []
                 if (name := (a.get("author") or {}).get("display_name"))],
        url=paper_url(raw),
    )


def _phrase(term: str) -> str:
    """Quote short phrases; group longer ones so all their words must appear."""
    words = len(term.split())
    if words == 1:
        return term
    return f'"{term}"' if words <= 3 else f"({term})"


def _params(expression: str) -> dict[str, str]:
    return {"filter": f"title_and_abstract.search:{expression},is_retracted:false"}


def build_queries(terms: list[str], min_year: int = 0) -> list[tuple[str, dict[str, str]]]:
    """Pairs come first so the intersections fill the pool before single terms."""
    queries = [(f"{a} + {b}", _params(f"{_phrase(a)} AND {_phrase(b)}"))
               for a, b in combinations(terms, 2)]
    for term in terms:
        if len(term.split()) > 4:  # a question: use the more forgiving full search
            queries.append((term, {"search": term, "filter": "is_retracted:false"}))
        else:
            queries.append((term, _params(term)))
    if min_year:
        for _, params in queries:
            params["filter"] += f",from_publication_date:{min_year}-01-01"
    return queries


def merge(result_lists: list[tuple[str, list[dict]]], pair_count: int) -> list[Work]:
    """Take one result from each list in turn: all pair lists first, then singles."""
    chosen: dict[str, Work] = {}
    titles: dict[str, str] = {}
    for group in (result_lists[:pair_count], result_lists[pair_count:]):
        labelled = [[(label, raw) for raw in results] for label, results in group]
        for row in zip_longest(*labelled):
            for label, raw in filter(None, row):
                work = parse_work(raw)
                if is_excluded(work):
                    continue
                title_key = " ".join(work.title.lower().split())
                existing = work.id if work.id in chosen else titles.get(title_key)
                if existing:
                    if label not in chosen[existing].matched:
                        chosen[existing].matched.append(label)
                elif len(chosen) < POOL_SIZE:
                    work.matched = [label]
                    chosen[work.id] = work
                    if title_key:
                        titles[title_key] = work.id
    return list(chosen.values())


class FileCache:
    """Stands in for the retrieval_cache table until the database is built."""

    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def _path(self, key: str) -> Path:
        return self.directory / f"{CACHE_VERSION}-{key}.json"

    def get(self, key: str) -> tuple[list[Work], float] | None:
        try:
            data = json.loads(self._path(key).read_text(encoding="utf-8"))
            return [Work(**w) for w in data["works"]], time.time() - data["saved_at"]
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def put(self, key: str, works: list[Work]) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        ignore = self.directory / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")  # keep the cache out of Git
        data = {"saved_at": time.time(), "works": [asdict(w) for w in works]}
        self._path(key).write_text(json.dumps(data), encoding="utf-8")


async def retrieve(text: str, client: OpenAlexClient, cache: FileCache | None = None,
                   refresh: bool = False, min_year: int = 0) -> Pool:
    terms = normalize_terms(text)
    key = keyword_hash(terms) + (f"-from{min_year}" if min_year else "")
    cached = cache.get(key) if cache else None
    if cached and not refresh and cached[1] < CACHE_TTL_SECONDS:
        return Pool(terms, cached[0], from_cache=True)

    # Sorted, so that the same terms in any order give the same pool.
    queries = build_queries(sorted(terms), min_year)
    pages = await asyncio.gather(
        *(client.search_works(params) for _, params in queries), return_exceptions=True
    )
    results: list[tuple[str, list[dict]]] = []
    warnings: list[str] = []
    cost, pair_count = 0.0, 0
    pairs = len(terms) * (len(terms) - 1) // 2
    for position, ((label, _), page) in enumerate(zip(queries, pages, strict=True)):
        if isinstance(page, OpenAlexError):
            warnings.append(f"{label}: {page}")
        elif isinstance(page, BaseException):
            raise page
        else:
            cost += page.cost_usd
            results.append((label, page.results))
            pair_count += position < pairs

    if not results:
        if cached:
            return Pool(terms, cached[0], from_cache=True, stale=True, warnings=warnings)
        # The reasons only: this message is logged, and warnings start with the search terms.
        reasons = dict.fromkeys(w.partition(": ")[2] for w in warnings)
        raise OpenAlexError("; ".join(reasons))

    works = merge(results, pair_count)
    if cache and not warnings:  # never cache a partial pool
        cache.put(key, works)
    return Pool(terms, works, cost_usd=cost, warnings=warnings)
