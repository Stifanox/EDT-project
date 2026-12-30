"""Tabele i miary zgodności rankingów niezależne od GUI."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from itertools import combinations

import pandas as pd
from scipy.stats import kendalltau

from edt.models import SearchResult

Rankings = Mapping[str, Sequence[SearchResult]]


def _best_row(row: dict, rank_columns: Sequence[str]) -> tuple[int, str, str]:
    return min(row[key] for key in rank_columns if key in row), row["doc_name"], row["doc_id"]


def comparison_table(results: Rankings, *, normalize: bool = False) -> pd.DataFrame:
    """Połącz wyniki po identyfikatorze, zachowując pozycję i wynik każdej metody.

    Opcjonalna normalizacja min–max działa osobno dla każdej metody i jest przeznaczona
    do prezentacji. Stały wynik daje 1 wszystkim obecnym dokumentom. Braki pozostają puste.
    """
    rows: dict[str, dict] = {}
    rank_columns = []
    data_types = {}
    for method, hits in results.items():
        rank_col, score_col = f"{method}_rank", f"{method}_score"
        rank_columns.append(rank_col)
        data_types.update({rank_col: "Int64", score_col: "Float64"})
        if not hits:
            continue
        low = min(hit.score for hit in hits)
        high = max(hit.score for hit in hits)
        for hit in hits:
            row = rows.setdefault(hit.doc_id, {"doc_id": hit.doc_id, "doc_name": hit.doc_name})
            row[rank_col] = hit.rank
            row[score_col] = (
                ((hit.score - low) / (high - low) if high > low else 1.0)
                if normalize else hit.score
            )
    columns = ["doc_id", "doc_name", *data_types]
    return pd.DataFrame(
        sorted(rows.values(), key=lambda row: _best_row(row, rank_columns)), columns=columns
    ).astype(data_types)


def pairwise_metrics(results: Rankings, k: int = 10) -> pd.DataFrame:
    """Policz zgodność każdej pary wśród maksymalnie k wyników na metodę.

    Overlap to udział wspólnych dokumentów w krótszej liście. Jaccard dzieli liczebność
    części wspólnej przez liczebność sumy zbiorów. Obie miary mają wartość 0, gdy
    brakuje wspólnych dokumentów. Kendall τ-b mierzy zgodność kolejności tylko
    współdzielonych dokumentów i jest pusty przy mniej niż dwóch takich dokumentach.
    """
    top = {
        method: {hit.doc_id: hit.rank for hit in sorted(hits, key=lambda hit: hit.rank)[:max(0, k)]}
        for method, hits in results.items()
    }
    rows = []
    for (base, first), (other, second) in combinations(top.items(), 2):
        common = sorted(first.keys() & second.keys())
        count = len(common)
        short = min(len(first), len(second))
        total = len(first.keys() | second.keys())
        tau = None
        if count >= 2:
            tau = float(kendalltau([first[key] for key in common],
                                   [second[key] for key in common]).statistic)
        rows.append((base, other, count, count / short if short else 0.0,
                     count / total if total else 0.0, tau))
    return pd.DataFrame(
        rows, columns=["base", "other", "common", "overlap_at_k", "jaccard_at_k", "kendall_tau"],
    ).astype({"common": "Int64", "kendall_tau": "Float64"})


def rank_shifts(results: Rankings, base: str, other: str) -> pd.DataFrame:
    """Zwróć zmianę pozycji i oba zbiory dokumentów unikalnych dla metody.

    Dodatnia różnica oznacza awans w drugiej metodzie, ujemna oznacza spadek.
    Brak pozycji w jednej metodzie pozostawia różnicę pustą.
    """
    table = comparison_table({base: results.get(base, ()), other: results.get(other, ())})
    base_rank = table[f"{base}_rank"]
    other_rank = table[f"{other}_rank"]
    return pd.DataFrame({
        "doc_id": table["doc_id"],
        "doc_name": table["doc_name"],
        "base_rank": base_rank,
        "other_rank": other_rank,
        "delta_rank": base_rank - other_rank,
    })
