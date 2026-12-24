"""The evaluation in eval/: checks, judge, review sheet and the whole run, with stand-ins."""
import asyncio
import json
import sys
from pathlib import Path

from test_api import FakeModel, fake_openalex

from app.clients.llm import LLMReply
from app.pipeline.retrieve import FileCache

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "eval"))

import run
from scorers import checks, judge, review


def gap(id_, title, text, work_ids, one_sided=False):
    return {"id": id_, "title": title, "text": text, "work_ids": work_ids, "topics": [],
            "domain": "", "one_sided": one_sided}


def cluster(found):
    return {"id": "c", "label": "l", "gap": found}


def test_checks_count_what_is_wrong():
    works = {"W1": {"doi": "https://doi.org/1", "year": 2024}, "W2": {"doi": None, "year": 2020}}
    first = gap("g1", "Biochar and runoff", "How does biochar change urban runoff?", ["W1", "W2"])
    same = gap("g2", "Runoff and biochar", "Does biochar change runoff in urban soil?",
               ["W1", "W9"], one_sided=True)
    long = gap("g3", "Reefs", "word " * 50, ["W2", "W1"])
    facts, rows = checks.check_map(
        {"clusters": [cluster(first), cluster(same), cluster(long), cluster(None)]}, works)
    assert facts == {"clusters": 4, "gaps": 3}
    assert [r["repeats_another"] for r in rows] == [False, True, True]  # wording, then papers
    assert [r["invalid_citations"] for r in rows] == [0, 1, 0]
    assert [r["follows_format"] for r in rows] == [True, True, False]
    assert [r["without_doi"] for r in rows] == [1, 0, 1]


def test_review_sheet_ticks_are_read():
    sheet = """## set
### Theme
**Gap: Kept**
- [x] Worth pursuing
- [ ] Papers support it
- [ ] Not already answered (quick search)
Note: looks ok
### Theme
**Gap: Rejected**
- [ ] Worth pursuing
Note: links are wrong
### Theme
**Gap: Not looked at**
- [ ] Worth pursuing
Note: skipped
"""
    found = review.read(sheet)
    assert set(found) == {"Kept", "Rejected"}
    assert (found["Kept"]["worth"], found["Kept"]["supported"]) == (True, False)


class Judge:
    model = "judge"

    def __init__(self, *replies):
        self.replies = list(replies)

    async def complete(self, system, user, schema, max_tokens):
        text = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return LLMReply(text, 0.1, 0.05, 100, 20)


GOOD = json.dumps({"support": 4, "usefulness": 3, "specificity": 2, "answered": False,
                   "reason": "broad"})


def test_judge_retries_once_then_gives_up():
    item = gap("g1", "T <x>", "Open?", ["W1"])
    rating, used_in, _ = asyncio.run(judge.rate(Judge("nonsense", GOOD), item, []))
    assert rating["support"] == 4 and used_in == 200
    rating, _, _ = asyncio.run(judge.rate(Judge(GOOD.replace("4", "9")), item, []))
    assert rating is None
    assert "<x>" not in judge.prompt(item, [])


def test_whole_run(tmp_path):
    async def once(**more):
        spend = run.Spend(more.pop("limit", 1.0), 0.1, 0.5)
        async with fake_openalex() as openalex:
            return await run.evaluate(
                ["biochar, runoff", "reefs, noise"], openalex, FakeModel(), Judge(GOOD), spend,
                FileCache(tmp_path / "cache"), tmp_path / "fixtures",
                progress=lambda _: None, **more)

    scores, maps, sections = asyncio.run(once(repeat=2))
    assert len(maps) == len(sections) == 2 and len(list((tmp_path / "fixtures").iterdir())) == 2
    summary = run.summarise(scores, {"T": {"worth": False, "supported": True}})
    assert summary["support"] == 4 and summary["stability"] == 100
    assert summary["invalid_citations"] == 0
    assert summary["agree_worth"] == summary["agree_support"] == 100
    meta = {"when": "now", "model": "fake", "prompt_version": "v1", "judge": "judge", "sets": 2,
            "sets_run": 2, "spent_usd": 0.001}
    report = {"meta": meta, "summary": summary, "sets": scores}
    worse = {"meta": meta, "summary": {**summary, "support": 5}}
    card = run.scorecard(report, worse)
    assert "| Papers support the gap (AI judge, 1-5) | 4.0 | 5.0 | worse |" in card

    again, _, _ = asyncio.run(once(saved=maps))  # an earlier run, scored again from the kept papers
    assert run.summarise(again, {})["support"] == 4
    stopped, maps, _ = asyncio.run(once(limit=0.0))
    assert stopped == maps == []
