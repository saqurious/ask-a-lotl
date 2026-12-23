"""Generate clusters and gaps for sample interest sets and write a review sheet.

  uv run --project api --group eval python eval/try_generate.py --limit 1
  uv run --project api --group eval python eval/try_generate.py
  uv run --project api python eval/try_generate.py --terms "biochar, urban runoff"

Calls the model in your .env file, so hosted endpoints may charge for it.
"""
import argparse
import asyncio
import json
import statistics
import sys
import time
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from app.clients.llm import LLMClient, LLMError
from app.clients.openalex import OpenAlexClient, OpenAlexError
from app.config import get_settings
from app.pipeline.generate import MapResult, generate_map
from app.pipeline.graph import build_graph
from app.pipeline.retrieve import FileCache, Work, retrieve
from app.pipeline.validate import InvalidOutput


def review_section(text: str, result: MapResult, works: dict[str, Work]) -> str:
    lines = [f"## {text}", "", f"**Hub:** {result.hub}", ""]
    for cluster in result.clusters:
        lines += [f"### {cluster.label}", cluster.summary, ""]
        gap = cluster.gap
        if not gap:
            lines += [f"_No gap. {cluster.note}_", ""]
            continue
        lines += [f"**Gap: {gap.title}**", "", gap.text, "",
                  f"Topics: {'; '.join(gap.topics)}", ""]
        if gap.one_sided:
            lines += ["_Check: the cited papers touch only one of the two topics._", ""]
        for work_id in gap.work_ids:
            work = works[work_id]
            link = work.url
            lines.append(f"- [{work.title}]({link}) ({work.year})")
        lines += ["", "- [ ] Worth pursuing", "- [ ] Papers support it",
                  "- [ ] Not already answered (quick search)", ""]
    return "\n".join(lines)


def show(result: MapResult) -> None:
    print(f"  Hub: {result.hub}")
    for cluster in result.clusters:
        print(f"   * {cluster.label}")
        if cluster.gap:
            print(f"     {cluster.gap.title}: {cluster.gap.text}")
        else:
            print(f"     no gap: {cluster.note}")
    print(f"  Clusters after {result.clusters_seconds:.1f}s, full map {result.total_seconds:.1f}s, "
          f"{result.calls} calls, {result.prompt_tokens} + {result.completion_tokens} tokens")


async def run(sets: list[str], refresh: bool, min_year: int | None) -> None:
    settings = get_settings()
    if min_year is None:
        min_year = settings.retrieval_min_year
    print(f"Papers: {f'from {min_year}' if min_year else 'any year'}, Zenodo and figshare excluded")
    cache = FileCache(settings.retrieval_cache_dir)
    reports = ROOT / "eval" / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")  # never overwrite a sheet you have filled in
    sheet = reports / f"review-{stamp}.md"
    data, sections, done = [], [], []
    async with (
        OpenAlexClient(settings.openalex_api_key, settings.openalex_base_url) as openalex,
        LLMClient(settings.llm_base_url, settings.llm_api_key, settings.llm_model,
                  settings.llm_reasoning_effort) as model,
    ):
        print(f"Model: {settings.llm_model} at {settings.llm_base_url}")
        for text in sets:
            print(f"\n{text}")
            try:
                started = time.perf_counter()
                pool = await retrieve(text, openalex, cache, refresh, min_year)
                cached = " (cached)" if pool.from_cache else ""
                print(f"  {len(pool.works)} papers in {time.perf_counter() - started:.1f}s{cached}")
                result = await generate_map(
                    model, pool.terms, pool.works, build_graph(pool.works),
                    settings.llm_context_tokens, settings.llm_max_parallel)
            except (OpenAlexError, LLMError, InvalidOutput, ValueError) as err:
                print(f"  FAILED: {err}")
                data.append({"input": text, "error": str(err)})
                continue
            show(result)
            done.append(result)
            works = {w.id: w for w in pool.works}
            data.append({"input": text, **asdict(result)})
            sections.append(review_section(text, result, works))
            # Written after every set, so an interrupted run keeps its results.
            header = f"# Gap review\n\nPapers from: {min_year or 'any year'}. Zenodo and figshare excluded.\n\n"
            sheet.write_text(header + "\n".join(sections), encoding="utf-8")
            (reports / f"generation-{stamp}.json").write_text(
                json.dumps(data, indent=2), encoding="utf-8")

    if done:
        good = sum(sum(c.gap is not None for c in r.clusters) >= 2 for r in done)
        median = statistics.median(r.total_seconds for r in done)
        print(f"\n{len(done)} of {len(sets)} sets ran; {good} have at least 2 gaps.")
        print(f"Median full map: {median:.1f}s. Tokens: "
              f"{sum(r.prompt_tokens for r in done)} in, "
              f"{sum(r.completion_tokens for r in done)} out.")
        print(f"Review sheet: {sheet}")


def main() -> None:
    sys.stdout.reconfigure(errors="replace")  # text may not fit the console encoding
    ap = argparse.ArgumentParser(description="Try cluster and gap generation.")
    ap.add_argument("--terms", help="one interest set, comma separated")
    ap.add_argument("--limit", type=int, help="only run the first N sets")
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
        asyncio.run(run(sets[: args.limit], args.refresh, args.min_year))
    except (OpenAlexError, LLMError) as err:
        sys.exit(str(err))


if __name__ == "__main__":
    main()
