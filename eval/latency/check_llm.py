"""Check an OpenAI-compatible LLM endpoint for Ask-a-Lotl.

Place at:  eval/latency/check_llm.py
Install:   pip install openai
Run:       python eval/latency/check_llm.py --model <name>

Settings come from command-line options, environment variables, or a .env file
in the repository root: LLM_BASE_URL, LLM_API_KEY, LLM_MODEL.
"""
import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

try:
    from openai import OpenAI, APIConnectionError, APIStatusError
except ImportError:
    sys.exit("The 'openai' package is missing. Run: pip install openai")

HERE = Path(__file__).resolve()
REPO = HERE.parents[2] if len(HERE.parents) > 2 and HERE.parent.name == "latency" else Path.cwd()

TOPICS = {"T1": "Coral reef restoration", "T2": "Biochar", "T3": "Urban stormwater runoff",
          "T4": "Biomimetic materials", "T5": "Marine microplastics", "T6": "Bio-composite substrates"}

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["hub", "clusters"],
    "properties": {
        "hub": {"type": "string"},
        "clusters": {"type": "array", "minItems": 4, "maxItems": 4, "items": {
            "type": "object", "additionalProperties": False,
            "required": ["id", "label", "summary", "topic_ids"],
            "properties": {"id": {"type": "string"}, "label": {"type": "string"},
                           "summary": {"type": "string"},
                           "topic_ids": {"type": "array", "items": {"type": "string"}}}}}}}


def load_dotenv():
    path = REPO / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def chat(client, model, prompt, max_tokens, response_format=None):
    """Stream one request and return text, timings and token usage."""
    kwargs = dict(model=model, messages=[{"role": "user", "content": prompt}],
                  max_tokens=max_tokens, temperature=0, stream=True)
    if response_format:
        kwargs["response_format"] = response_format
    start = time.perf_counter()
    try:
        stream = client.chat.completions.create(stream_options={"include_usage": True}, **kwargs)
    except APIStatusError as err:
        if "stream_options" not in str(err):
            raise
        stream = client.chat.completions.create(**kwargs)
    parts, first, usage, finish = [], None, None, None
    for chunk in stream:
        if chunk.usage:
            usage = chunk.usage
        if not chunk.choices:
            continue
        finish = chunk.choices[0].finish_reason or finish
        delta = chunk.choices[0].delta
        extra = delta.model_extra or {}
        if first is None and (delta.content or extra.get("reasoning") or extra.get("reasoning_content")):
            first = time.perf_counter()
        if delta.content:
            parts.append(delta.content)
    end = time.perf_counter()
    text = "".join(parts)
    tokens = usage.completion_tokens if usage else max(1, len(text) // 4)
    gen = end - first if first else 0
    return {"text": text, "ttft": (first or end) - start, "total": end - start,
            "tps": tokens / gen if gen > 0.05 else None, "tokens": tokens,
            "prompt_tokens": usage.prompt_tokens if usage else None,
            "usage_reported": bool(usage), "finish": finish}


def parse_map(text):
    """Return None if the cluster map is valid, else the reason it is not."""
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    cleaned = re.sub(r"^\s*```(?:json)?|```\s*$", "", cleaned.strip()).strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as err:
        return f"not valid JSON ({err.msg})"
    if not isinstance(data, dict) or not isinstance(data.get("hub"), str):
        return "missing 'hub'"
    clusters = data.get("clusters")
    if not isinstance(clusters, list) or len(clusters) != 4:
        return "expected exactly 4 clusters"
    for c in clusters:
        if not isinstance(c, dict) or not all(isinstance(c.get(k), str) for k in ("id", "label", "summary")):
            return "a cluster is missing id, label or summary"
        ids = c.get("topic_ids")
        if not isinstance(ids, list) or not ids or any(i not in TOPICS for i in ids):
            return "topic_ids missing or not from the list given"
    return None


def report(name, ok, detail):
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    return ok


def main():
    load_dotenv()
    ap = argparse.ArgumentParser(description="Check an OpenAI-compatible LLM endpoint.")
    ap.add_argument("--base-url", default=os.getenv("LLM_BASE_URL", "http://localhost:11434/v1"))
    ap.add_argument("--api-key", default=os.getenv("LLM_API_KEY", "local"))
    ap.add_argument("--model", default=os.getenv("LLM_MODEL"))
    ap.add_argument("--long-tokens", type=int, default=6000, help="approximate size of the long prompt")
    ap.add_argument("--json-runs", type=int, default=3)
    args = ap.parse_args()

    client = OpenAI(base_url=args.base_url, api_key=args.api_key, timeout=600, max_retries=0)
    print(f"Endpoint: {args.base_url}")

    # 1. Connection
    try:
        names = [m.id for m in client.models.list().data]
    except APIConnectionError:
        sys.exit("[FAIL] connection: nothing answered. Is the server running and the URL right?")
    except APIStatusError as err:
        print(f"[WARN] could not list models (HTTP {err.status_code}); continuing")
        names = []
    if not args.model:
        sys.exit("No model set. Use --model or LLM_MODEL. Server offers: " + (", ".join(names) or "unknown"))
    print(f"Model: {args.model}")
    if names and args.model not in names:
        print("[WARN] model not in the server's list: " + ", ".join(names))

    results = {"base_url": args.base_url, "model": args.model}
    checks = []
    try:
        print("Warming up (the first load can take a while)...")
        results["warmup_seconds"] = round(chat(client, args.model, "Say OK.", 200)["total"], 1)

        # 2. Streaming and speed
        r = chat(client, args.model, "Explain in about 250 words how coral reefs are restored.", 1000)
        speed = r["tps"]
        results.update(ttft_seconds=round(r["ttft"], 2), tokens_per_second=round(speed, 1) if speed else None,
                       usage_reported=r["usage_reported"])
        est = "" if r["usage_reported"] else " (estimated; server reports no usage)"
        checks.append(report("streaming", bool(r["text"]) and speed is not None,
                             f"first token {r['ttft']:.2f}s, "
                             f"{f'{speed:.0f} tokens/s{est}' if speed else 'speed not measurable'}"))

        # 3. Structured output
        prompt = ("Group these research topics into exactly 4 clusters around one intersection hub.\n"
                  + "\n".join(f"{k}: {v}" for k, v in TOPICS.items())
                  + "\nReply with JSON only, matching this schema:\n" + json.dumps(SCHEMA))
        fmt = {"type": "json_schema", "json_schema": {"name": "cluster_map", "schema": SCHEMA, "strict": True}}
        passed, problems = 0, []
        for _ in range(args.json_runs):
            try:
                out = chat(client, args.model, prompt, 2000, fmt)
            except APIStatusError as err:
                if err.status_code not in (400, 422):
                    raise
                fmt = None
                out = chat(client, args.model, prompt, 2000)
            problem = parse_map(out["text"])
            if problem:
                problems.append(problem + (" (hit token limit)" if out["finish"] == "length" else ""))
            else:
                passed += 1
        results.update(json_passed=passed, json_runs=args.json_runs, json_schema_mode=fmt is not None,
                       json_problems=problems)
        mode = "schema mode accepted" if fmt else "schema mode rejected, prompt only"
        checks.append(report("JSON output", passed == args.json_runs,
                             f"{passed}/{args.json_runs} valid, {mode}"
                             + (f"; {problems[0]}" if problems else "")))

        # 4. Long prompt
        filler = "This study examines biochar filters for urban runoff and reports mixed results. "
        body = filler * (args.long_tokens * 4 // len(filler))
        prompt = f"The first code is ALPHA-7319.\n{body}\nThe last code is OMEGA-4628.\nReply with both codes only."
        try:
            r = chat(client, args.model, prompt, 1000)
            found = "7319" in r["text"] and "4628" in r["text"]
            results.update(long_prompt_ok=found, long_prompt_tokens=r["prompt_tokens"],
                           long_prompt_ttft_seconds=round(r["ttft"], 2))
            detail = f"{r['prompt_tokens'] or 'unknown'} prompt tokens, first token {r['ttft']:.2f}s"
            if not found:
                detail += ". A code is missing: the prompt was probably cut off. Raise the server's context size"
            checks.append(report("long prompt", found, detail))
        except APIStatusError as err:
            results["long_prompt_ok"] = False
            checks.append(report("long prompt", False, f"rejected: {err.message[:200]}"))
        long_ttft = results.get("long_prompt_ttft_seconds", results["ttft_seconds"])

        # 5. Parallel requests
        def job(start):
            return chat(client, args.model, f"Count from {start} to {start + 199}, comma separated.", 300)

        single = job(100)["total"]
        began = time.perf_counter()
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(job, (300, 500)))
        ratio = (time.perf_counter() - began) / single
        verdict = "run in parallel" if ratio < 1.4 else "queue up" if ratio > 1.7 else "partly overlap"
        results.update(parallel_ratio=round(ratio, 2))
        print(f"[INFO] two requests at once {verdict} ({ratio:.1f}x the time of one)")
    except APIConnectionError:
        sys.exit("[FAIL] connection lost or timed out during the checks.")
    except APIStatusError as err:
        sys.exit(f"[FAIL] server error {err.status_code}: {err.message[:300]}")

    if speed:
        estimate = 1.5 + 5 * long_ttft + 1100 / speed
        results["rough_map_seconds_one_at_a_time"] = round(estimate, 1)
        print(f"[INFO] rough full-map time, calls one after another: {estimate:.0f}s (target 6-10s)")

    safe = re.sub(r"[^A-Za-z0-9._-]", "-", args.model)
    out = REPO / "eval" / "reports" / f"llm-check-{safe}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"Saved: {out}")
    sys.exit(0 if all(checks) else 1)


if __name__ == "__main__":
    main()
