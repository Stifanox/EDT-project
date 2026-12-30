"""Weryfikacja metryk i ręcznie oznaczonego korpusu ewaluacyjnego."""

from __future__ import annotations

from math import log2

import pytest

from edt.search.evaluation import evaluate, load_dataset, score_ranking
from edt.search.keyword import KeywordSearchEngine


def test_metrics_reward_early_hits_and_penalize_short_lists():
    relevant = {"a", "b", "c"}
    scores = score_ranking(["noise", "a", "b", "c"], relevant, k=3)
    assert scores.precision == pytest.approx(2 / 3)
    assert scores.recall == pytest.approx(2 / 3)
    assert scores.mrr == pytest.approx(1 / 2)
    assert scores.ndcg == pytest.approx((1 / log2(3) + 1 / log2(4)) /
                                        (1 + 1 / log2(3) + 1 / log2(4)))
    assert score_ranking(["a"], relevant, 3).precision == pytest.approx(1 / 3)
    assert score_ranking(["a", "a"], relevant, 3).recall == pytest.approx(1 / 3)
    assert score_ranking([], relevant, 3).ndcg == 0
    assert score_ranking(["a"], set(), 3).mrr == 0
    with pytest.raises(ValueError, match="dodatnia"):
        score_ranking(["a"], relevant, 0)


def test_dataset_covers_both_languages_and_uses_existing_documents(sample_docs):
    names, queries = load_dataset()
    assert len(queries) == len({query.query for query in queries}) == 16
    assert {query.language for query in queries} == {"pl", "en"}
    assert names <= {doc.name for doc in sample_docs}
    assert all(query.relevant <= names for query in queries)
    corpus = [doc for doc in sample_docs if doc.name in names]
    results = evaluate({"keyword": KeywordSearchEngine()}, corpus, queries, k=3)
    assert len(results) == 16
    literal = results.loc[results["query"] == '"Paris Agreement"'].iloc[0]
    assert literal["recall"] == literal["mrr"] == literal["ndcg"] == 1
