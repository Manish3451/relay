"""A free, offline text embedding: hashed bag of words (the "hashing trick"), 256 numbers per text.

    "Do you fix boilers on Saturday?" ─► words + word pairs ─► each hashed to one of 256 slots (±1)
                                      ─► the vector, scaled to length 1 ─► cosine similarity in pgvector

It is LEXICAL: it matches shared words ("boiler" ~ "boilers" after light stemming), not meaning ("heater" will
not match "boiler"). That is a known trade-off for zero cost and no model download; the full-text rank in
search.py covers word forms, and a neural embedding adapter can replace this function later.
"""

from __future__ import annotations

import hashlib
import math
import re

from app.db.models import EMBEDDING_DIM

STOPWORDS = frozenset(
    "a an and are as at be but by can do does for from have how i if in is it its me my of on or our so that the "
    "their there this to was we what when where which who will with you your".split())
_WORD = re.compile(r"[a-z0-9]+")


def _stem(word: str) -> str:
    for suffix in ("ing", "ies", "es", "s", "ed"):
        if len(word) > len(suffix) + 2 and word.endswith(suffix):
            return word[: -len(suffix)] + ("y" if suffix == "ies" else "")
    return word


def tokens(text: str) -> list[str]:
    return [_stem(w) for w in _WORD.findall(text.lower()) if w not in STOPWORDS]


def _slot(feature: str) -> tuple[int, float]:
    digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
    n = int.from_bytes(digest, "big")
    return n % EMBEDDING_DIM, 1.0 if (n >> 63) & 1 else -1.0


def embed(text: str) -> list[float]:
    """Unit-length vector; all zeros when the text has no content words (search then skips the vector part)."""
    words = tokens(text)
    vec = [0.0] * EMBEDDING_DIM
    for feature in words + [f"{a} {b}" for a, b in zip(words, words[1:], strict=False)]:
        i, sign = _slot(feature)
        vec[i] += sign
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm else vec
