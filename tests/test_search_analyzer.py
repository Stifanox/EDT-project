"""Analiza języka, składni i offsetów bez pobierania modeli."""

from __future__ import annotations

import pytest

from edt.search.analyzer import Analyzer, ParsedQuery, QueryClause


@pytest.mark.parametrize(
    ("text", "lang", "expected"),
    [
        ("Jedziemy naszymi samochodami samochodów samochodem.", "pl",
         ["jechać", "samochód", "samochód", "samochód"]),
        ("The CARS were running between cities.", "en", ["car", "run", "city"]),
        ("samochodów running", None, ["samochód", "run"]),
        ("cars samochodem", "unknown", ["car", "samochód"]),
        ("  i oraz ", "pl", []),
    ],
)
def test_analyze(text, lang, expected):
    assert Analyzer().analyze(text, lang) == expected


def test_polish_inflections_share_a_lemma():
    assert Analyzer().analyze("samochody samochodów samochodem", "pl") == ["samochód"] * 3


def test_parser_preserves_phrases_and_and_precedence():
    assert Analyzer().parse_query('kot AND "pies i kot" OR miasto „stacje ładowania”') == (
        ParsedQuery((
            (QueryClause("kot"), QueryClause("pies i kot", phrase=True)),
            (QueryClause("miasto"), QueryClause("stacje ładowania", phrase=True)),
        ))
    )


def test_incomplete_query_and_operators_inside_quotes():
    assert Analyzer().parse_query('OR "AND OR" OR "" AND "pies').alternatives == (
        (QueryClause("AND OR", phrase=True),),
        (QueryClause("pies"),),
    )
    assert Analyzer().parse_query('OR "" AND').alternatives == ()


def test_offsets_refer_to_original_text_including_decomposed_letters():
    text = "  ŁÓDŹ w sa\u0328dzie."
    tokens = list(Analyzer().tokens(text, "pl"))
    assert [text[token.start:token.end] for token in tokens] == ["ŁÓDŹ", "w", "sa\u0328dzie"]
    assert tokens[1].is_stopword
    assert tokens[2].term == "sąd"
