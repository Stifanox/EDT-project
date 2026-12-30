"""Sprawdzenie dopasowania, rankingu i aktualizacji indeksu słów kluczowych."""

from __future__ import annotations

from dataclasses import replace

import pytest

from edt.search.keyword import KeywordSearchEngine


@pytest.fixture
def engine(tiny_docs):
    engine = KeywordSearchEngine()
    engine.rebuild(tiny_docs)
    return engine


def test_implicit_and_explicit_or_and_precedence(engine):
    assert engine.search("kot pies") == []
    assert {r.doc_id for r in engine.search("kot OR pies AND Warszawa")} == {"d1", "d2"}
    assert [r.doc_id for r in engine.search("kot OR pies AND mleko")] == ["d1"]
    assert engine.search("kot AND samochód") == []
    assert engine.search("kot OR pies", top_k=0) == []


def test_phrase_keeps_stopwords_and_order(engine):
    assert [r.doc_id for r in engine.search('"siedzieć na macie"')] == ["d1"]
    assert engine.search('"siedzieć macie"') == []
    assert engine.search('"mleko Kot"') == []
    assert [r.doc_id for r in engine.search('"on the mat"')] == ["d3"]


def test_polish_inflection_and_highlighting(engine, tiny_docs):
    text = "Początek długiego dokumentu. " * 25 + "Dla samochodów, samochodem i samochodu."
    engine.add_document(replace(tiny_docs[3], text=text, language="pl"))
    result = engine.search("samochody")[0]
    assert result.details["matched_terms"] == ["samochód"]
    assert result.details["term_counts"] == {"samochód": 3}
    expected = ["samochodów", "samochodem", "samochodu"]
    assert result.details["highlight_terms"] == expected
    assert [result.snippet[start:end] for start, end in result.snippet_highlights] == expected


def test_bm25_and_incremental_replacement(engine, tiny_docs):
    engine.add_document(replace(tiny_docs[1], text="Kot " + "odległy " * 100, language="pl"))
    assert [r.doc_id for r in engine.search("kot")] == ["d1", "d2"]
    assert engine.search("pies") == []
    engine.remove_document("d1")
    engine.remove_document("nonexistent")
    assert [r.doc_id for r in engine.search("kot")] == ["d2"]
    engine.rebuild(tiny_docs)
    assert [r.doc_id for r in engine.search("kot")] == ["d1"]


def test_demo_keywords_find_original_polish_document(sample_docs):
    engine = KeywordSearchEngine()
    engine.rebuild(sample_docs)
    assert engine.search("samochody elektryczne")[0].doc_name.startswith("pl_01")
