"""Metryki obliczane na małych rankingach o znanym wyniku."""

from __future__ import annotations

import pandas as pd
import pytest

from edt.models import SearchResult
from edt.search.compare import comparison_table, pairwise_metrics, rank_shifts


def _ranking(method, *ids):
    return [SearchResult(doc_id, f"{doc_id}.txt", 1.0 / rank, rank, method)
            for rank, doc_id in enumerate(ids, 1)]


def test_comparison_keeps_positions_scores_and_missing_cells():
    results = {"a": _ranking("a", "1", "2"), "b": _ranking("b", "2", "3")}
    table = comparison_table(results).set_index("doc_id")
    assert table.loc["2", ["a_rank", "b_rank", "a_score", "b_score"]].tolist() == [2, 1, 0.5, 1]
    assert pd.isna(table.loc["1", "b_rank"])
    assert pd.isna(table.loc["3", "a_score"])
    normalized = comparison_table(results, normalize=True).set_index("doc_id")
    assert normalized.loc["2", ["a_score", "b_score"]].tolist() == [0.0, 1.0]
    assert table.loc["2", "a_score"] == 0.5


def test_pairwise_metrics_use_top_k_and_rank_order():
    results = {
        "a": _ranking("a", "1", "2", "3", "4"),
        "b": _ranking("b", "2", "1", "5", "4"),
        "c": _ranking("c", "1", "2"),
    }
    metrics = pairwise_metrics(results, k=3).set_index(["base", "other"])
    assert len(metrics) == 3
    assert metrics.loc[("a", "b"), "common"] == 2
    assert metrics.loc[("a", "b"), "overlap_at_k"] == pytest.approx(2 / 3)
    assert metrics.loc[("a", "b"), "jaccard_at_k"] == pytest.approx(0.5)
    assert metrics.loc[("a", "b"), "kendall_tau"] == pytest.approx(-1)
    assert metrics.loc[("a", "c"), "overlap_at_k"] == pytest.approx(1)
    assert metrics.loc[("a", "c"), "kendall_tau"] == pytest.approx(1)


def test_rank_shifts_retains_unique_documents():
    results = {"a": _ranking("a", "1", "2", "3"), "b": _ranking("b", "2", "1", "4")}
    shifts = rank_shifts(results, "a", "b").set_index("doc_id")
    assert shifts.loc["1", "delta_rank"] == -1
    assert shifts.loc["2", "delta_rank"] == 1
    assert pd.isna(shifts.loc["3", "other_rank"])
    assert pd.isna(shifts.loc["4", "base_rank"])
    assert pd.isna(shifts.loc["4", "delta_rank"])


def test_empty_and_disjoint_rankings():
    assert comparison_table({}).empty
    assert rank_shifts({}, "a", "b").empty
    assert pairwise_metrics({"a": []}).empty
    results = {"a": _ranking("a", "1"), "b": _ranking("b", "2"), "c": []}
    for row in pairwise_metrics(results).itertuples():
        assert row.common == row.overlap_at_k == row.jaccard_at_k == 0
        assert pd.isna(row.kendall_tau)
    normalized = comparison_table(results, normalize=True)
    assert normalized["a_score"].dropna().tolist() == [1.0]
