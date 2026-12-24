"""Measure the quality of the clusters and research gaps, and compare runs.

Run from the project folder. It calls the model in your .env file, so it costs money:
about a cent or less for one interest set, and it stops at --max-usd.

  uv run --project api --group eval python eval/run.py --limit 2
  uv run --project api --group eval python eval/run.py
  uv run --project api --group eval python eval/run.py --baseline eval/reports/scores-....json
  uv run --project api --group eval python eval/run.py --saved eval/reports/generation-....json \\
      --review eval/reports/review-....md

The papers for each interest set are kept in eval/fixtures, so that two runs differ only
by the prompt or model. See eval/README.md.
"""
import argparse
import asyncio
import json
import statistics
import sys
import time
from dataclasses import asdict
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "api"), str(ROOT / "eval")]

from app.clients.llm import LLMClient, LLMError
from app.clients.openalex import OpenAlexClient, OpenAlexError
from app.config import get_settings
from app.pipeline.generate import PROMPT_VERSION, MapResult, generate_map
from app.pipeline.graph import build_graph
from app.pipeline.normalize import keyword_hash, normalize_terms
from app.pipeline.retrieve import FileCache, Work, retrieve
from app.pipeline.validate import InvalidOutput
from scorers import checks, judge, review
from try_generate import review_section

# name in the report, label, True if higher is better (None: neither), unit
METRICS = [
    ("support", "Papers support the gap (AI judge, 1-5)", True, ""),
    ("usefulness", "Usefulness (AI judge, 1-5)", True, ""),
    ("specificity", "Specificity (AI judge, 1-5)", True, ""),
    ("answered", "Already answered by its papers (AI judge)", False, "%"),
    ("gap_rate", "Themes that got a gap", True, "%"),
    ("invalid_citations", "Citations of papers not supplied", False, ""),
    ("repeated", "Gaps repeating another gap", False, "%"),
    ("one_sided", "Gaps citing only one side of their pair", False, "%"),
    ("follows_format", "Gaps within the prompt's format", True, "%"),
    ("distinct_papers", "Citations that are different papers", True, "%"),
    ("without_doi", "Cited papers without a DOI", False, "%"),
    ("cited_year", "Median year of cited papers", None, ""),
    ("stability", "Same papers cited on a repeat run", True, "%"),
    ("seconds", "Seconds per map (median)", False, ""),
    ("usd", "Cost per map in USD", False, ""),
    ("your_worth", "Worth pursuing (your ticks)", True, "%"),
    ("your_support", "Papers support it (your ticks)", True, "%"),
    ("agree_worth", "Judge agrees with you on usefulness", True, "%"),
    ("agree_support", "Judge agrees with you on support", True, "%"),
]


class Spend:
    def __init__(self, limit: float, price_in: float, price_out: float):
        self.limit, self.price_in, self.price_out = limit, price_in, price_out
        self.total = 0.0

    def add(self, tokens_in: int, tokens_out: int) -> float:
        usd = (tokens_in * self.price_in + tokens_out * self.price_out) / 1_000_000
        self.total += usd
        return usd

    @property
    def reached(self) -> bool:
        return self.total >= self.limit


async def load_pool(text: str, openalex, cache, fixtures: Path, refresh: bool,
                    min_year: int) -> tuple[list[str], list[Work]]:
    """The kept papers for this interest set, else fetched now and kept."""
    path = fixtures / f"{keyword_hash(normalize_terms(text))}.json"
    if path.exists() and not refresh:
        kept = json.loads(path.read_text(encoding="utf-8"))
        if kept["min_year"] == min_year:
            return kept["terms"], [Work(**w) for w in kept["works"]]
    pool = await retrieve(text, openalex, cache, refresh, min_year)
    fixtures.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"terms": pool.terms, "min_year": min_year,
                                "works": [asdict(w) for w in pool.works]}), encoding="utf-8")
    return pool.terms, pool.works


def stability(maps: list[dict]) -> float | None:
    """How much two runs on the same papers cite in common, averaged over the pairs of runs."""
    cited = [{i for c in m["clusters"] if c.get("gap") for i in c["gap"]["work_ids"]}
             for m in maps]
    pairs = [checks.overlap(a, b) for a, b in combinations(cited, 2)]
    return statistics.mean(pairs) if pairs else None


def _share(flags: list) -> float | None:
    return 100 * sum(flags) / len(flags) if flags else None


def _mean(values: list) -> float | None:
    return statistics.mean(values) if values else None


def summarise(sets: list[dict], ticks: dict) -> dict:
    """One number per measure, over every gap of every set that ran."""
    done = [s for s in sets if "error" not in s]
    gaps = [g for s in done for g in s["gaps"]]
    rated = [g for g in gaps if g.get("judge")]
    cited = sum(len(g["work_ids"]) for g in gaps)
    found = sum(g["cited_found"] for g in gaps)
    years = [y for g in gaps for y in g["cited_years"]]
    known = [g["invalid_citations"] for g in gaps if g["invalid_citations"] is not None]
    seconds = [s["seconds"] for s in done if s["seconds"]]
    both = [(g, ticks[g["title"]]) for g in rated if g["title"] in ticks]
    return {
        **{name: _mean([g["judge"][name] for g in rated]) for name in judge.SCORES},
        "answered": _share([g["judge"]["answered"] for g in rated]),
        "gap_rate": 100 * len(gaps) / total if (total := sum(s["clusters"] for s in done)) else None,
        "invalid_citations": sum(known) if known else None,
        "repeated": _share([g["repeats_another"] for g in gaps]),
        "one_sided": _share([g["one_sided"] for g in gaps]),
        "follows_format": _share([g["follows_format"] for g in gaps]),
        # Within one map: the same paper in two maps is no fault.
        "distinct_papers": 100 * sum(len({i for g in s["gaps"] for i in g["work_ids"]})
                                     for s in done) / cited if cited else None,
        "without_doi": 100 * sum(g["without_doi"] for g in gaps) / found if found else None,
        "cited_year": statistics.median(years) if years else None,
        "stability": 100 * _mean(stable) if (stable := [s["stability"] for s in done
                                             if s.get("stability") is not None]) else None,
        "seconds": statistics.median(seconds) if seconds else None,
        "usd": _mean([s["usd"] for s in done if s["usd"] is not None]),
        "your_worth": _share([t["worth"] for t in ticks.values()]),
        "your_support": _share([t["supported"] for t in ticks.values()]),
        # The judge's "yes" is a rating of 4 or more.
        "agree_worth": _share([(g["judge"]["usefulness"] >= 4) == t["worth"] for g, t in both]),
        "agree_support": _share([(g["judge"]["support"] >= 4) == t["supported"] for g, t in both]),
    }


async def evaluate(sets: list[str], openalex, model, judge_model, spend: Spend, cache,
                   fixtures: Path, *, saved: list[dict] | None = None, repeat: int = 1,
                   refresh: bool = False, min_year: int = 0, context_tokens: int = 16384,
                   max_parallel: int = 4, progress=print) -> tuple[list[dict], list[dict], list[str]]:
    """Make (or take) a map for each set and score it.

    Returns the scores, the maps in the form of a generation file, and review sheet sections.
    """
    scores, maps, sections = [], [], []
    for number, text in enumerate(sets):
        if spend.reached:
            progress(f"Stopped at the spending limit, with {len(sets) - number} sets not run.")
            break
        progress(f"\n{text}")
        usd, stable = None, None
        try:
            if saved is None:
                terms, works = await load_pool(text, openalex, cache, fixtures, refresh, min_year)
                graph = build_graph(works)
                runs: list[MapResult] = []
                usd = 0.0
                for _ in range(repeat):
                    made = await generate_map(model, terms, works, graph, context_tokens,
                                              max_parallel)
                    runs.append(made)
                    usd += spend.add(made.prompt_tokens, made.completion_tokens)
                    if spend.reached:
                        break
                usd /= len(runs)
                data = {"input": text, **asdict(runs[0])}
                stable = stability([asdict(r) for r in runs])
                sections.append(review_section(text, runs[0], {w.id: w for w in works}))
            else:
                data = saved[number]
                if "error" in data:
                    raise ValueError(data["error"])
                try:
                    _, works = await load_pool(text, openalex, cache, fixtures, False, min_year)
                except (OpenAlexError, ValueError) as err:
                    progress(f"  Its papers could not be fetched, so some checks are skipped: {err}")
                    works = []
        except (OpenAlexError, LLMError, InvalidOutput, ValueError) as err:
            progress(f"  FAILED: {err}")
            scores.append({"input": text, "error": str(err)})
            continue
        maps.append(data)
        papers = {w.id: asdict(w) for w in works}
        facts, gaps = checks.check_map(data, papers)
        if saved is not None:
            for gap in gaps:  # papers fetched later may differ, which is not the model's fault
                gap["invalid_citations"] = None
        for gap in gaps:
            cited = [papers[i] for i in gap["work_ids"] if i in papers]
            if judge_model is None or spend.reached or len(cited) < len(gap["work_ids"]):
                continue
            try:
                rating, tokens_in, tokens_out = await judge.rate(judge_model, gap, cited)
            except LLMError as err:
                progress(f"  Could not rate '{gap['title']}': {err}")
                continue
            spend.add(tokens_in, tokens_out)
            gap["judge"] = rating
        scores.append({"input": text, **facts, "gaps": gaps, "stability": stable,
                       "seconds": data.get("total_seconds"), "usd": usd})
        rated = [g["judge"] for g in gaps if g.get("judge")]
        average = ", ".join(f"{n} {statistics.mean(r[n] for r in rated):.1f}" for n in judge.SCORES)
        progress(f"  {facts['gaps']} gaps in {facts['clusters']} themes"
                 + (f"; {average}" if rated else ""))
    return scores, maps, sections


def _show(value, unit: str, name: str) -> str:
    if value is None:
        return "-"
    if name == "usd":
        return f"{value:.4f}"
    if unit == "%":
        return f"{value:.0f}%"
    return f"{value:.0f}" if name in ("invalid_citations", "cited_year") else f"{value:.1f}"


def scorecard(report: dict, baseline: dict | None = None) -> str:
    meta, now = report["meta"], report["summary"]
    before = baseline["summary"] if baseline else {}
    lines = [
        "# Evaluation scorecard", "",
        (f"{meta['when']}. Model `{meta['model']}`, prompt {meta['prompt_version']}, "
         f"judge `{meta['judge'] or 'none'}`. {meta['sets_run']} of {meta['sets']} interest sets; "
         f"about ${meta['spent_usd']:.3f} spent."), "",
    ]
    if meta.get("reviewed"):
        lines += [f"Your review ticks cover {meta['reviewed']} gaps.", ""]
    if baseline:
        old = baseline["meta"]
        lines += [(f"Compared with {old['when']}: model `{old['model']}`, prompt "
                   f"{old['prompt_version']}, judge `{old['judge'] or 'none'}`."), ""]
        if old["judge"] != meta["judge"] or old["sets"] != meta["sets"]:
            lines += ["**The judge or the interest sets differ, so read the changes with care.**", ""]
        lines += ["| Measure | Now | Before | Change |", "|---|---|---|---|"]
    else:
        lines += ["| Measure | Result |", "|---|---|"]
    for name, label, higher, unit in METRICS:
        value, was = now.get(name), before.get(name)
        if value is None and was is None:
            continue
        row = f"| {label} | {_show(value, unit, name)} |"
        if baseline:
            mark = "-"
            if value is not None and was is not None:
                if _show(value, unit, name) == _show(was, unit, name):
                    mark = "same"
                else:
                    mark = "" if higher is None else ("better" if (value > was) == higher else "worse")
            row += f" {_show(was, unit, name)} | {mark} |"
        lines.append(row)
    rated = [(s["input"], g) for s in report["sets"] if "error" not in s
             for g in s["gaps"] if g.get("judge")]
    if rated:
        lines += ["", "## Weakest gaps", "", "Read these first.", ""]
        rated.sort(key=lambda item: sum(item[1]["judge"][n] for n in judge.SCORES))
        for text, gap in rated[:5]:
            r = gap["judge"]
            lines.append(f"- **{gap['title']}** ({text}). Support {r['support']}, usefulness "
                         f"{r['usefulness']}, specificity {r['specificity']}. {r['reason']}")
    failed = [s for s in report["sets"] if "error" in s]
    if failed:
        lines += ["", "## Sets that failed", ""] + [f"- {s['input']}: {s['error']}" for s in failed]
    lines += ["", ("A model's ratings are for comparing runs, not proof of quality. A change of "
                   "a few tenths, or on a few sets, can be chance."), ""]
    return "\n".join(lines)


async def run(args: argparse.Namespace, sets: list[str], saved: list[dict] | None) -> None:
    settings = get_settings()
    min_year = settings.retrieval_min_year if args.min_year is None else args.min_year
    judge_name = None if args.no_judge else (args.judge_model or settings.llm_model)
    spend = Spend(args.max_usd, settings.llm_input_usd_per_mtok, settings.llm_output_usd_per_mtok)
    reports = ROOT / "eval" / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    baseline = json.loads(Path(args.baseline).read_text(encoding="utf-8")) if args.baseline else None
    ticks = review.read(Path(args.review).read_text(encoding="utf-8-sig")) if args.review else {}

    def client(name: str) -> LLMClient:
        return LLMClient(settings.llm_base_url, settings.llm_api_key, name,
                         settings.llm_reasoning_effort)

    async with OpenAlexClient(settings.openalex_api_key, settings.openalex_base_url) as openalex:
        # A saved run is only scored, so it needs a model for the judge alone.
        model = None if saved is not None else client(settings.llm_model)
        judge_model = client(judge_name) if judge_name else None
        try:
            scores, maps, sections = await evaluate(
                sets, openalex, model, judge_model, spend,
                FileCache(settings.retrieval_cache_dir), ROOT / "eval" / "fixtures",
                saved=saved, repeat=max(1, args.repeat), refresh=args.refresh, min_year=min_year,
                context_tokens=settings.llm_context_tokens, max_parallel=settings.llm_max_parallel)
        finally:
            for used in (model, judge_model):
                if used:
                    await used.__aexit__()

    made_by = next((m for m in maps if m.get("model")), {})
    stamp = time.strftime("%Y%m%d-%H%M%S")
    report = {
        "meta": {"when": time.strftime("%Y-%m-%d %H:%M"),
                 "model": made_by.get("model", settings.llm_model),
                 "prompt_version": made_by.get("prompt_version", PROMPT_VERSION),
                 "judge": judge_name, "sets": len(sets), "reviewed": len(ticks),
                 "sets_run": sum("error" not in s for s in scores), "spent_usd": spend.total},
        "summary": summarise(scores, ticks), "sets": scores,
    }
    (reports / f"scores-{stamp}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    card = scorecard(report, baseline)
    (reports / f"scorecard-{stamp}.md").write_text(card, encoding="utf-8")
    print("\n" + card)
    print(f"Saved: eval/reports/scorecard-{stamp}.md and scores-{stamp}.json")
    if saved is None and maps:
        (reports / f"generation-{stamp}.json").write_text(json.dumps(maps, indent=2),
                                                          encoding="utf-8")
        (reports / f"review-{stamp}.md").write_text("# Gap review\n\n" + "\n".join(sections),
                                                    encoding="utf-8")
        print(f"To add your own view, tick eval/reports/review-{stamp}.md")


def main() -> None:
    sys.stdout.reconfigure(errors="replace")  # text may not fit the console encoding
    ap = argparse.ArgumentParser(description="Measure the quality of clusters and gaps.")
    ap.add_argument("--terms", help="one interest set, comma separated")
    ap.add_argument("--limit", type=int, help="only the first N sets")
    ap.add_argument("--repeat", type=int, default=1,
                    help="make each map this many times, to measure stability")
    ap.add_argument("--no-judge", action="store_true", help="automatic checks only")
    ap.add_argument("--judge-model", help="rate with another model on the same endpoint")
    ap.add_argument("--max-usd", type=float, default=0.25, help="stop at this cost (default 0.25)")
    ap.add_argument("--baseline", help="an earlier scores-*.json to compare with")
    ap.add_argument("--saved", help="score a generation-*.json file instead of making new maps")
    ap.add_argument("--review", help="a review-*.md you have ticked, for the same maps")
    ap.add_argument("--refresh", action="store_true", help="fetch the papers again")
    ap.add_argument("--min-year", type=int, help="only papers from this year on")
    args = ap.parse_args()
    saved = None
    if args.saved:
        saved = json.loads(Path(args.saved).read_text(encoding="utf-8"))
        sets = [m["input"] for m in saved]
    elif args.terms:
        sets = [args.terms]
    else:
        import yaml

        sets = yaml.safe_load((ROOT / "eval" / "topics.yaml").read_text(encoding="utf-8")) or []
        if not sets:
            sys.exit("eval/topics.yaml is empty.")
    if args.limit:
        sets = sets[: args.limit]
    try:
        asyncio.run(run(args, sets, saved))
    except (OpenAlexError, LLMError) as err:
        sys.exit(str(err))


if __name__ == "__main__":
    main()
