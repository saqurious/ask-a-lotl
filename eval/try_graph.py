"""Build the topic graph for sample interest sets and print it for review.

  uv run --project api --group eval python eval/try_graph.py
  uv run --project api python eval/try_graph.py --terms "biochar, urban runoff"
"""
import argparse
import asyncio
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from app.clients.openalex import OpenAlexClient, OpenAlexError
from app.config import get_settings
from app.pipeline.graph import ConceptGraph, build_graph
from app.pipeline.retrieve import FileCache, retrieve


def show(graph: ConceptGraph, milliseconds: float) -> None:
    topics = graph.topics
    print(f"  {graph.work_count} papers, {len(topics)} topics, {len(graph.edges)} links, "
          f"{len(graph.communities)} communities, {milliseconds:.0f} ms")
    print("  Largest communities:")
    for community in graph.communities[:5]:
        names = "; ".join(topics[t].name for t in community.topic_ids[:3])
        print(f"   - {community.work_count} papers: {names}")
    if graph.bridges:
        print("  Bridge topics: " + "; ".join(topics[t].name for t in graph.bridges))
    if graph.gaps:
        print("  Candidate gaps:")
        for number, gap in enumerate(graph.gaps, 1):
            a, b = topics[gap.topic_a], topics[gap.topic_b]
            cross = f"  [{a.lead_term} x {b.lead_term}]" if gap.spans_terms else ""
            print(f"   {number}. {a.name} ({len(a.work_ids)}) + {b.name} ({len(b.work_ids)}): "
                  f"{gap.together} together, {gap.expected} expected{cross}")
    if graph.notice:
        print(f"  NOTE {graph.notice}")


async def run(sets: list[str], refresh: bool, min_year: int | None) -> None:
    settings = get_settings()
    if min_year is None:
        min_year = settings.retrieval_min_year
    print(f"Papers: {f'from {min_year}' if min_year else 'any year'}, Zenodo and figshare excluded")
    cache = FileCache(settings.retrieval_cache_dir)
    report = []
    async with OpenAlexClient(settings.openalex_api_key, settings.openalex_base_url) as client:
        for text in sets:
            print(f"\n{text}")
            try:
                pool = await retrieve(text, client, cache, refresh, min_year)
            except (OpenAlexError, ValueError) as err:
                print(f"  FAILED: {err}")
                report.append({"input": text, "error": str(err)})
                continue
            for warning in pool.warnings:
                print(f"  WARNING {warning}")
            started = time.perf_counter()
            graph = build_graph(pool.works)
            show(graph, (time.perf_counter() - started) * 1000)
            data = asdict(graph)
            data["edges"] = [[a, b, n] for (a, b), n in graph.edges.items()]
            report.append({"input": text, **data})
    out = ROOT / "eval" / "reports" / "graph.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nFull results: {out}")


def main() -> None:
    sys.stdout.reconfigure(errors="replace")  # names may not fit the console encoding
    ap = argparse.ArgumentParser(description="Try the topic graph.")
    ap.add_argument("--terms", help="one interest set, comma separated")
    ap.add_argument("--refresh", action="store_true", help="ignore the retrieval cache")
    ap.add_argument("--min-year", type=int,
                    help="only papers from this year on (default: RETRIEVAL_MIN_YEAR, 0 = all)")
    args = ap.parse_args()
    if args.terms:
        sets = [args.terms]
    else:
        import yaml

        path = ROOT / "eval" / "topics.yaml"
        sets = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        if not sets:
            sys.exit("eval/topics.yaml is empty.")
    try:
        asyncio.run(run(sets, args.refresh, args.min_year))
    except OpenAlexError as err:
        sys.exit(str(err))


if __name__ == "__main__":
    main()
