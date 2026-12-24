"""Read the ticks and notes from a review sheet you have filled in."""
import re

BOXES = {"worth": "Worth pursuing", "supported": "Papers support it",
         "open": "Not already answered"}
_SKIPPED = {"", "na", "n/a", "skip", "skipped"}


def read(text: str) -> dict[str, dict]:
    """Reviewed gaps by title. A gap with no tick and no real note was not reviewed."""
    found = {}
    for section in re.split(r"(?m)^(?=#{2,3} )", text):
        title = re.search(r"\*\*Gap: (.+?)\*\*", section)
        if not title:
            continue
        ticks = {key: bool(re.search(rf"(?mi)^- \[x\] {label}", section))
                 for key, label in BOXES.items()}
        note = re.search(r"(?mi)^Note:(.*)$", section)
        note = note.group(1).strip() if note else ""
        if any(ticks.values()) or note.lower() not in _SKIPPED:
            found[title.group(1).strip()] = {**ticks, "note": note}
    return found
