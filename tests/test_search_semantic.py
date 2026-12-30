"""Testy fragmentów, cache i wielojęzycznej trafności."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from edt.search.chunking import chunk_text
from edt.search.semantic import SemanticSearchEngine


class FixtureEncoder:
    def __init__(self) -> None:
        self.batches: list[list[str]] = []

    def encode(self, texts, *, normalize_embeddings):
        assert normalize_embeddings
        self.batches.append(list(texts))
        return [
            [2.0, 0.0] if "target" in text else [0.6, 0.8] if "related" in text else [0.0, 1.0]
            for text in texts
        ]


def test_chunk_offsets_and_overlap():
    text = "  Zażółć\n\t gęślą   jaźń.  Tak. Teraz."
    chunks = chunk_text(text, max_words=3, overlap=1)
    assert [text[c.start:c.end] for c in chunks] == [
        "Zażółć\n\t gęślą   jaźń.", "jaźń.  Tak. Teraz.",
    ]
    assert chunks[0].start == 2
    assert chunk_text("  \n") == ()
    assert len(chunk_text("a b c", max_words=3, overlap=2)) == 1
    with pytest.raises(ValueError, match="Zakładka"):
        chunk_text(text, max_words=2, overlap=2)


def test_semantic_uses_max_chunk_score_and_threshold(tiny_docs, tmp_path):
    docs = [
        replace(tiny_docs[0], text="filler " * 120 + "target!", language="en"),
        replace(tiny_docs[1], text="related phrase", language="en"),
        replace(tiny_docs[2], text="different meaning", language="en"),
    ]
    encoder = FixtureEncoder()
    engine = SemanticSearchEngine(cache_dir=tmp_path, encoder=encoder, min_similarity=0.7)
    engine.rebuild(docs)
    assert not encoder.batches  # indeksowanie odkłada ładowanie i kodowanie
    assert engine.search("target", doc_filter=set()) == []
    assert not encoder.batches
    [hit] = engine.search("target")
    assert hit.doc_id == "d1" and hit.score == pytest.approx(1.0)
    assert hit.details["chunk_index"] > 0
    assert hit.snippet == docs[0].text[hit.details["chunk_start"]:hit.details["chunk_end"]]
    assert hit.snippet.endswith("target!")
    assert [hit.snippet[s:e] for s, e in hit.snippet_highlights] == ["target"]

    permissive = SemanticSearchEngine(cache_dir=tmp_path, encoder=encoder, min_similarity=0.2)
    permissive.rebuild(docs)
    hits = permissive.search("target", doc_filter={"d2", "d3"})
    assert [(hit.doc_id, hit.score) for hit in hits] == [("d2", pytest.approx(0.6))]


def test_disk_cache_restart_model_change_and_corruption(tiny_docs, tmp_path):
    doc = replace(tiny_docs[0], text="target in a document", language="en")

    def search(model_name, document):
        encoder = FixtureEncoder()
        engine = SemanticSearchEngine(
            model_name=model_name, cache_dir=tmp_path, encoder=encoder,
        )
        engine.add_document(document)
        assert engine.search("target")
        return encoder.batches

    assert search("fixture-v1", doc) == [["target"], [doc.text]]
    [cache_file] = tmp_path.glob("*.npz")
    assert search("fixture-v1", doc) == [["target"]]
    assert search("fixture-v2", doc) == [["target"], [doc.text]]
    changed = replace(doc, text="target changed even with the same content hash")
    assert search("fixture-v1", changed) == [["target"], [changed.text]]
    cache_file.write_bytes(b"invalid numpy archive")
    assert search("fixture-v1", doc) == [["target"], [doc.text]]
    assert search("fixture-v1", doc) == [["target"]]


def test_invalid_encoder_shape(tiny_docs, tmp_path):
    class BadEncoder:
        def encode(self, texts, *, normalize_embeddings):
            return np.zeros(2)

    engine = SemanticSearchEngine(cache_dir=tmp_path, encoder=BadEncoder())
    engine.rebuild(tiny_docs)
    with pytest.raises(ValueError, match="niepoprawne wektory"):
        engine.search("kot")


@pytest.mark.slow
def test_bilingual_demo(sample_docs, tmp_path):
    engine = SemanticSearchEngine(cache_dir=tmp_path)
    engine.rebuild(sample_docs)
    cars = {hit.doc_name[:5] for hit in engine.search("pojazdy na prąd")}
    assert {"pl_01", "pl_06", "en_01"} <= cars
    curie = {hit.doc_name[:5] for hit in engine.search("Nobel radioactivity")}
    assert "pl_02" in curie
