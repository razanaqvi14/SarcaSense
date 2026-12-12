"""Tokenisation for SarcaSense-RNN v2, copied from the v2 research notebook.

The notebook compared five cleaning pipelines and kept the one with the best validation
accuracy: "minimal" (Unicode-normalise, lowercase, split into words and single punctuation
marks; no stemming, no stop-word removal). The vocabulary was built from these tokens, so
any change here needs retraining.
"""
import re
import unicodedata

_TOKEN_RE = re.compile(r"[a-z0-9]+|[^\sa-z0-9]")
_WORD_RE = re.compile(r"[a-z0-9]")


def minimal_tokens(text: str) -> list[str]:
    t = unicodedata.normalize("NFKC", text).lower()
    return _TOKEN_RE.findall(t)


def has_word(tokens: list[str]) -> bool:
    """True if at least one token contains a letter or digit (emoji-only input has none)."""
    return any(_WORD_RE.search(t) for t in tokens)


CLEANERS = {"minimal": minimal_tokens}
