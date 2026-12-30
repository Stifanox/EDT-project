"""Wybór kontekstu i podświetleń na podstawie offsetów dopasowanych tokenów."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from edt.config import SNIPPET_WIDTH
from edt.search.analyzer import Token
from edt.textproc import make_snippet_at


def match_context(
    text: str, tokens: Sequence[Token], weights: Mapping[int, float]
) -> tuple[str, tuple[tuple[int, int], ...], list[str]]:
    """Wybierz okno o największej sumie dopasowań i zwróć formy z tekstu."""
    matches = sorted(weights)
    if not matches:
        return make_snippet_at(text, 0, 0)[0], (), []

    left = 0
    score = 0.0
    best_score = -1.0
    best_start = best_end = 0
    for right, index in enumerate(matches):
        score += weights[index]
        end = tokens[index].end
        while left < right and end - tokens[matches[left]].start > SNIPPET_WIDTH:
            score -= weights[matches[left]]
            left += 1
        if score > best_score:
            best_score = score
            best_start, best_end = tokens[matches[left]].start, end

    snippet, offset = make_snippet_at(text, best_start, best_end)
    highlights = tuple(
        (token.start - offset, token.end - offset)
        for token in (tokens[index] for index in matches)
        if offset <= token.start and token.end <= offset + len(snippet)
    )
    forms = list(dict.fromkeys(text[tokens[i].start:tokens[i].end].lower() for i in matches))
    return snippet, highlights, forms
