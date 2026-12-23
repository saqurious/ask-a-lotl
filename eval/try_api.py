"""Send interests to the running API and print each event as it arrives.

Start the API first (from the repository root):
    uv run --project api uvicorn app.main:app --app-dir api
Then, in a second terminal:
    uv run --project api python eval/try_api.py --interests "sleep, social media"
"""
import argparse
import json
import sys
import time

import httpx


def describe(name: str, data: dict) -> str:
    if name == "status":
        return data["step"]
    if name == "papers":
        source = "cache" if data["from_cache"] else "OpenAlex"
        return f"{len(data['works'])} papers from {source} for: {', '.join(data['terms'])}"
    if name == "clusters":
        lines = [data["hub"]] + [f"    {c['id']}  {c['label']}" for c in data["clusters"]]
        return "\n".join(lines)
    if name == "gap":
        gap = data["gap"]
        if not gap:
            return f"{data['cluster_id']}  no gap. {data['note']}"
        return f"{data['cluster_id']}  {gap['title']}\n    {gap['text']}"
    if name == "done":
        return (f"{data['gaps']} gaps, seconds {data['seconds']}, tokens {data['tokens']}, "
                f"model {data['model']}")
    return f"{data.get('status')} {data.get('title')}: {data.get('detail')}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--interests", default="sleep, adolescent mental health, social media")
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    args = ap.parse_args()
    sys.stdout.reconfigure(errors="replace")  # Windows consoles lack some characters

    start = time.perf_counter()
    name, ended = "", False
    try:
        with httpx.stream("POST", f"{args.url}/v1/explorations",
                          json={"interests": args.interests}, timeout=300) as response:
            if response.status_code != 200:
                response.read()
                print(f"HTTP {response.status_code}: {response.text}")
                return 1
            for line in response.iter_lines():
                if line.startswith("event: "):
                    name = line.removeprefix("event: ")
                elif line.startswith("data: "):
                    data = json.loads(line.removeprefix("data: "))
                    print(f"[{time.perf_counter() - start:5.1f} s] {name}: {describe(name, data)}",
                          flush=True)
                    ended = name in ("done", "error")
                    if name == "error":
                        return 1
    except httpx.ConnectError:
        print(f"Cannot reach the API at {args.url}. Is uvicorn running?")
        return 1
    if not ended:
        print("The stream stopped before it finished. Check the API log.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
