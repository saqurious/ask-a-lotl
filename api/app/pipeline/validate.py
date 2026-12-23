"""Check model output before anything is shown (design step 5, first part)."""
import json
import re


class InvalidOutput(Exception):
    """The model's reply cannot be used. The message is sent back on retry."""


def parse_json(text: str) -> dict:
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as err:
        raise InvalidOutput(f"not valid JSON ({err.msg})") from err
    if not isinstance(data, dict):
        raise InvalidOutput("the reply is not a JSON object")
    return data


def _text(data: dict, key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise InvalidOutput(f"'{key}' is missing")
    return value.strip()


def check_clusters(data: dict, topic_ids: set[str], pair_count: int, expected: int) -> dict:
    hub = _text(data, "hub")
    raw = data.get("clusters")
    if not isinstance(raw, list) or len(raw) < expected:
        raise InvalidOutput(f"expected {expected} clusters")
    clusters, used_pairs = [], set()
    for item in raw[:expected]:
        if not isinstance(item, dict):
            raise InvalidOutput("a cluster is not an object")
        ids = [i for i in item.get("topic_ids") or [] if i in topic_ids]
        if not ids:
            raise InvalidOutput("a cluster has no topic IDs from the list")
        pair = item.get("pair")
        if not isinstance(pair, int) or not 1 <= pair <= pair_count or pair in used_pairs:
            pair = 0
        used_pairs.add(pair)
        clusters.append({"label": _text(item, "label"), "summary": _text(item, "summary"),
                         "topic_ids": ids, "pair": pair})
    return {"hub": hub, "clusters": clusters}


def check_gap(data: dict, supplied_ids: set[str]) -> dict | None:
    """Return the gap, or None when the model says there is none.

    A gap that cites a paper it was not given is rejected.
    """
    if data.get("found") is False:
        return None
    title, gap = _text(data, "title"), _text(data, "gap")
    ids = data.get("work_ids")
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        raise InvalidOutput("'work_ids' must be a list of paper IDs")
    unknown = [i for i in ids if i not in supplied_ids]
    if unknown:
        raise InvalidOutput(f"cites papers that were not supplied: {', '.join(unknown)}")
    ids = list(dict.fromkeys(ids))
    if len(ids) < 2:
        raise InvalidOutput("cite at least 2 papers")
    return {"title": title, "gap": gap, "work_ids": ids[:4]}
