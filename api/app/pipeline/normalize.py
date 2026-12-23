"""Turn the text of the interest box into a clean list of search terms."""
import hashlib
import re

MAX_TERMS = 4


def normalize_terms(text: str) -> list[str]:
    """Split on commas, semicolons and new lines; clean, de-duplicate, keep four.

    Punctuation is removed because it has a special meaning in OpenAlex queries.
    Lower-casing stops words such as AND or NOT acting as search operators.
    """
    terms: list[str] = []
    for part in re.split(r"[,;\n]+", text):
        cleaned = " ".join(re.sub(r"[^\w\s-]|_", " ", part).lower().split())
        cleaned = cleaned.strip("- ")
        if cleaned and cleaned not in terms:
            terms.append(cleaned)
    if not terms:
        raise ValueError("Enter at least one interest.")
    return terms[:MAX_TERMS]


def keyword_hash(terms: list[str]) -> str:
    """Same terms in any order give the same hash."""
    return hashlib.sha256("|".join(sorted(terms)).encode()).hexdigest()[:24]
