"""Analiza polskiego i angielskiego tekstu oraz składni zapytań."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache

from edt.textproc import STOPWORDS_EN, STOPWORDS_PL, detect_language

_WORD = r"\w+(?:[\u0300-\u036f]+\w*)*"
_WORDS = re.compile(_WORD)
_QUERY_PARTS = re.compile(r'"([^"]*)"|„([^”"]*)[”"]|“([^”]*)”|(' + _WORD + ")")
_STOPWORDS = {
    "pl": STOPWORDS_PL | frozenset(
        "aczkolwiek bowiem byłby byłyby byłem byłam chociaż choć ciebie cię czym "
        "czymś czemu czegokolwiek dlań dokąd dopóki dopiero iż którędy któż "
        "którą którymi któremu mi mnie mój moje nas nasz nam "
        "nią niech niej niego niemu obok ową owym pana pani sam siebie sobą "
        "stąd stamtąd swój swoją ten tobie tobą twoje twój ty wam was wasz wy znów".split()
    ),
    "en": STOPWORDS_EN | frozenset(
        "across almost along already although always among around because became become "
        "beside between both during each either else enough even ever every few former "
        "further herself himself itself last later least many may me might mine much must "
        "my neither never next nor now off once only onto ought ours ourselves own per "
        "rather same since still themselves therefore thus together too toward until "
        "upon us very whatever whenever whether whoever whose within without yet "
        "yours yourself yourselves re ve ll don isn aren wasn weren doesn didn".split()
    ),
}


@lru_cache(maxsize=65_536)
def _lemma(word: str, languages: tuple[str, ...]) -> str:
    from simplemma import lemmatize

    return lemmatize(word, lang=languages) if word.isalpha() else word


@dataclass(frozen=True, slots=True)
class Token:
    """Lemat i zakres formy powierzchniowej w oryginalnym tekście."""

    term: str
    start: int
    end: int
    is_stopword: bool


@dataclass(frozen=True, slots=True)
class QueryClause:
    """Pojedyncze słowo lub fraza wymagająca dopasowania obok siebie."""

    text: str
    phrase: bool = False


@dataclass(frozen=True, slots=True)
class ParsedQuery:
    """Alternatywy OR, z których każda łączy klauzule przez AND."""

    alternatives: tuple[tuple[QueryClause, ...], ...]


class Analyzer:
    def tokens(self, text: str, lang: str | None = None) -> Iterator[Token]:
        """Zwróć także stop-słowa i offsety potrzebne do dopasowywania fraz."""
        if lang in _STOPWORDS:
            languages = (lang,)
            stopwords = _STOPWORDS[lang]
        else:
            languages = ("en", "pl") if detect_language(text) == "en" else ("pl", "en")
            stopwords = _STOPWORDS["pl"] | _STOPWORDS["en"]

        for match in _WORDS.finditer(text):
            word = unicodedata.normalize("NFC", match.group()).lower()
            term = word if word in stopwords else _lemma(word, languages)
            yield Token(term, match.start(), match.end(), word in stopwords or term in stopwords)

    def analyze(self, text: str, lang: str | None = None) -> list[str]:
        """Zwróć lematy treściowe z tekstu w porządku występowania."""
        return [token.term for token in self.tokens(text, lang) if not token.is_stopword]

    def parse_query(self, query: str) -> ParsedQuery:
        """Zachowaj frazy i zastosuj pierwszeństwo AND przed OR."""
        alternatives: list[tuple[QueryClause, ...]] = []
        clauses: list[QueryClause] = []
        for match in _QUERY_PARTS.finditer(query):
            phrase = next((part for part in match.groups()[:3] if part is not None), None)
            word = match[4]
            if phrase is not None:
                if _WORDS.search(phrase):
                    clauses.append(QueryClause(phrase, phrase=True))
            elif word == "OR":
                if clauses:
                    alternatives.append(tuple(clauses))
                    clauses.clear()
            elif word != "AND":
                clauses.append(QueryClause(word))
        if clauses:
            alternatives.append(tuple(clauses))
        return ParsedQuery(tuple(alternatives))
