"""Split a document into chunks the agent can quote: about 500 characters, cut at paragraph or sentence ends,
with the last sentence of one chunk repeated at the start of the next so an answer that spans the cut is still
found whole in one chunk."""

from __future__ import annotations

import re

TARGET = 500
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _sentences(paragraph: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_END.split(paragraph) if s.strip()]


def chunk_text(text: str, target: int = TARGET) -> list[str]:
    paragraphs = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text or "")]
    sentences: list[str] = []
    for p in paragraphs:
        if p:
            sentences.extend(_sentences(p) or [p])
            sentences.append("\n")  # paragraph break: a preferred place to cut
    chunks: list[str] = []
    current: list[str] = []

    def size(parts: list[str]) -> int:
        return sum(len(s) + 1 for s in parts if s != "\n")

    for s in sentences:
        if s == "\n":
            if size(current) >= target * 0.6:
                chunks.append(" ".join(x for x in current if x != "\n"))
                current = []
            continue
        if current and size(current) + len(s) > target:
            chunks.append(" ".join(x for x in current if x != "\n"))
            tail = [x for x in current if x != "\n"][-1:]  # overlap: repeat the last sentence
            current = tail if len(tail[0]) < target / 2 else []
        current.append(s)
    rest = " ".join(x for x in current if x != "\n").strip()
    if rest and (not chunks or not chunks[-1].endswith(rest)):
        chunks.append(rest)
    return [c for c in chunks if c.strip()]
