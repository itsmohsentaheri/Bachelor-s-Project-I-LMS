"""Shared Unicode handling for Persian graph inputs and comparison keys."""
import re
import unicodedata
from functools import lru_cache


@lru_cache(maxsize=4096)
def _normalize_cached(value: str) -> str:
    value = unicodedata.normalize("NFKC", value)
    value = value.translate(str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "هٔ"}))
    value = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", value)
    value = re.sub(r"[\s\u200c\u200d]+", " ", value)
    return value.strip().casefold()


def normalize_text(value: str) -> str:
    """Normalize a string for comparison keys and lexical scoring.

    The source-verification pass normalizes the whole document corpus for
    every atom (IDF) and re-normalizes passages across scoring passes, so the
    pure per-string work is memoized. The cache is capped and thread-safe;
    callers still get the same return value for the same input.
    """
    return _normalize_cached(value or "")
