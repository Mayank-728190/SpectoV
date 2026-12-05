"""Deterministic passage selection. A lexical match is NOT semantic entailment."""

import re
from collections.abc import Iterator

from neuroroute.contracts import ChunkHit, Citation, ComponentOutput

# Remove question scaffolding, never negative words, identifiers or numbers.
_STOP = frozenset(
    "a an the what who which where when how is are was were does do did in at for of to and "
    "on according document please tell me about".split()
)
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_BREAK = re.compile(r"[.!?](?=\s|$)|\n+")


def tokens(text: str) -> list[str]:
    return [w for w in _TOKEN.findall(text.casefold()) if w not in _STOP]


def spans(text: str) -> Iterator[tuple[int, int]]:
    start = 0
    for boundary in _BREAK.finditer(text):
        end = boundary.end()
        part = text[start:end]
        if part.strip():
            yield start + len(part) - len(part.lstrip()), start + len(part.rstrip())
        start = end
    tail = text[start:]
    if tail.strip():
        yield start + len(tail) - len(tail.lstrip()), start + len(tail.rstrip())


def extract(query: str, hits: list[ChunkHit], has_more: bool) -> ComponentOutput:
    terms = set(tokens(query))
    best: Citation | None = None
    best_key = (0.0, 0.0)
    for hit in hits:
        for start, end in spans(hit.text):
            passage = hit.text[start:end]
            if passage.endswith("?"):
                continue  # A verbatim question is not an answer.
            content = set(tokens(passage))
            overlap = len(terms & content)
            if not overlap:
                continue
            # Coverage first; then prefer the more focused passage. Stable input order
            # breaks exact ties, not random UUIDs or database scan order.
            key = (overlap / len(terms), overlap / len(content))
            if key > best_key:
                best_key = key
                best = Citation(
                    document_id=hit.document_id,
                    chunk_id=hit.chunk_id,
                    filename=hit.filename,
                    position=hit.position,
                    start=start,
                    end=end,
                    text=passage,
                )
    return ComponentOutput(
        text=best.text if best else "",
        evidence=[best] if best else [],
        abstained=best is None,
        signals={"coverage": best_key[0], "more_hits": float(has_more)},
    )
