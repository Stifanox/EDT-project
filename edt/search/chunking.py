"""Podział dokumentu na nakładające się fragmenty z offsetami znakowymi."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

_WORD = re.compile(r"\S+")


@dataclass(frozen=True, slots=True)
class Chunk:
    start: int
    end: int


def chunk_spans(
    spans: Sequence[tuple[int, int]], size: int, overlap: int
) -> tuple[Chunk, ...]:
    """Zbuduj kolejne okna pozycji, bez dodatkowego okna po końcu dokumentu."""
    if not 0 <= overlap < size:
        raise ValueError("Zakładka musi być nieujemna i mniejsza niż rozmiar fragmentu.")
    chunks = []
    for start in range(0, len(spans), size - overlap):
        end = min(start + size, len(spans))
        chunks.append(Chunk(spans[start][0], spans[end - 1][1]))
        if end == len(spans):
            break
    return tuple(chunks)


def chunk_text(text: str, max_words: int = 80, overlap: int = 20) -> tuple[Chunk, ...]:
    """Podziel tekst na okna słów, zachowując pozycje w oryginalnym dokumencie."""
    return chunk_spans([match.span() for match in _WORD.finditer(text)], max_words, overlap)
