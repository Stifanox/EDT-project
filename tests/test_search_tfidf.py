"""Testy cosinusa, wyjaśnień i wektoryzacji na żądanie."""

from __future__ import annotations

from dataclasses import replace

import pytest

from edt.search.tfidf import TfidfSearchEngine


def test_lemmas_cosine_and_oov(tiny_docs):
    engine = TfidfSearchEngine()
    engine.rebuild([replace(tiny_docs[3], text="Samochodów elektrycznych", language="pl")])
    hit = engine.search("samochodem elektryczne")[0]
    assert hit.score == pytest.approx(1.0)
    weights = hit.details["term_weights"]
    assert set(weights) == {"samochód", "elektryczny"}
    assert sum(weights.values()) == pytest.approx(hit.score)
    assert [hit.snippet[s:e] for s, e in hit.snippet_highlights] == [
        "Samochodów", "elektrycznych",
    ]
    assert engine.search("nieznany") == []


def test_snippet_prefers_rare_weighted_terms(tiny_docs):
    engine = TfidfSearchEngine()
    engine.rebuild([
        replace(tiny_docs[0], text="Common " + "filler " * 70 + "zircon.", language="en"),
        *(replace(doc, text="Common word", language="en") for doc in tiny_docs[1:]),
    ])
    hit = engine.search("common zircon", doc_filter={"d1"})[0]
    assert hit.details["matched_terms"] == ["zircon", "common"]
    assert "zircon" in hit.snippet and "Common" not in hit.snippet


def test_refits_once_after_mutations(tiny_docs, monkeypatch):
    engine = TfidfSearchEngine()
    fit = engine._fit
    snapshots = []

    def count_fit():
        snapshots.append(set(engine._docs))
        return fit()

    monkeypatch.setattr(engine, "_fit", count_fit)
    engine.rebuild(tiny_docs)
    engine.remove_document("d1")
    engine.add_document(replace(tiny_docs[0], text="zebra", language="en"))
    assert not snapshots
    assert engine.search("kot") == []
    assert engine.search("zebras")[0].doc_id == "d1"
    assert snapshots == [{"d1", "d2", "d3", "d4"}]
    engine.rebuild([replace(tiny_docs[0], text="the and a", language="en")])
    assert engine.search("zebra") == []
    assert engine.search("word") == []
    assert len(snapshots) == 2
