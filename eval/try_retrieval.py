"""Run retrieval on sample interest sets and save the results for review.

  uv run --project api --group eval python eval/try_retrieval.py
  uv run --project api python eval/try_retrieval.py --terms "biochar, urban runoff"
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
from app.pipeline.retrieve import FileCache, retrieve


async def run(sets: list[str], refresh: bool, min_year: int | None) -> None:
    settings = get_settings()
    if min_year is None:
        min_year = settings.retrieval_min_year
    print(f"Papers: {f'from {min_year}' if min_year else 'any year'}, Zenodo and figshare excluded")
    cache = FileCache(settings.retrieval_cache_dir)
    report = []
    async with OpenAlexClient(settings.openalex_api_key, settings.openalex_base_url) as client:
        for text in sets:
            started = time.perf_counter()
            try:
                pool = await retrieve(text, client, cache, refresh, min_year)
            except (OpenAlexError, ValueError) as err:
                print(f"\n{text}\n  FAILED: {err}")
                report.append({"input": text, "error": str(err)})
                continue
            seconds = time.perf_counter() - started
            missing = sum(not w.abstract for w in pool.works)
            overlap = sum(any(" + " in m for m in w.matched) for w in pool.works)
            print(f"\n{', '.join(pool.terms)}")
            print(f"  {len(pool.works)} works ({overlap} from term pairs), "
                  f"{missing} without abstract")
            print(f"  {seconds:.1f}s, ${pool.cost_usd:.4f}{' (cached)' if pool.from_cache else ''}")
            for warning in pool.warnings:
                print(f"  WARNING {warning}")
            for work in pool.works[:5]:
                names = ", ".join(work.authors[:3]) or "authors not listed"
                more = " et al." if len(work.authors) > 3 else ""
                print(f"   - {work.title[:90]} ({work.year})\n     {names}{more}")
            report.append({"input": text, "seconds": round(seconds, 2), "cost_usd": pool.cost_usd,
                           "from_cache": pool.from_cache, "without_abstract": missing,
                           "from_pairs": overlap, "warnings": pool.warnings,
                           "works": [{k: v for k, v in asdict(w).items() if k != "abstract"}
                                     for w in pool.works]})
    out = ROOT / "eval" / "reports" / "retrieval.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nFull results: {out}")


def main() -> None:
    sys.stdout.reconfigure(errors="replace")  # paper titles may not fit the console encoding
    ap = argparse.ArgumentParser(description="Try paper retrieval.")
    ap.add_argument("--terms", help="one interest set, comma separated")
    ap.add_argument("--refresh", action="store_true", help="ignore the cache")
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
