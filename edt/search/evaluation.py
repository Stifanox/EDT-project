"""Ewaluacja wyszukiwarek na ręcznie oznaczonym podzbiorze korpusu przykładowego."""

from __future__ import annotations

import argparse
import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict, dataclass
from math import log2
from pathlib import Path

import pandas as pd

from edt import config
from edt.ingest import parse_file
from edt.interfaces import SearchEngine
from edt.models import Document, compute_hash
from edt.sample_data import iter_sample_files
from edt.search.keyword import KeywordSearchEngine
from edt.search.semantic import SemanticSearchEngine, SemanticSearchError
from edt.search.tfidf import TfidfSearchEngine
from edt.textproc import detect_language

_DATASET = config.ROOT_DIR / "data" / "eval" / "queries.json"
_METRICS = ("precision", "recall", "mrr", "ndcg")


@dataclass(frozen=True, slots=True)
class EvaluationQuery:
    query: str
    language: str
    relevant: frozenset[str]


@dataclass(frozen=True, slots=True)
class Metrics:
    precision: float
    recall: float
    mrr: float
    ndcg: float


def score_ranking(ranking: Sequence[str], relevant: Collection[str], k: int) -> Metrics:
    """Policz P@k, Recall@k, rangę odwrotną i binarne nDCG w pierwszych k pozycjach.

    P@k dzieli liczbę trafień przez k także wtedy, gdy ranking ma mniej wyników.
    Recall@k dzieli ją przez liczbę trafnych dokumentów w korpusie. Ranga odwrotna
    to 1 / pozycja pierwszego trafienia. nDCG waży każde trafienie przez
    1 / log2(pozycja + 1) i dzieli sumę wag przez najlepszą możliwą sumę.
    """
    if k < 1:
        raise ValueError("Liczba pozycji k musi być dodatnia.")
    unseen = set(relevant)
    positions = []
    for rank, name in enumerate(ranking[:k], 1):
        if name in unseen:
            positions.append(rank)
            unseen.remove(name)
    if not positions:
        return Metrics(0.0, 0.0, 0.0, 0.0)
    relevant_count = len(unseen) + len(positions)
    gain = sum(1 / log2(rank + 1) for rank in positions)
    ideal = sum(1 / log2(rank + 1) for rank in range(1, min(k, relevant_count) + 1))
    return Metrics(len(positions) / k, len(positions) / relevant_count,
                   1 / positions[0], gain / ideal)


def load_dataset(path: Path = _DATASET) -> tuple[frozenset[str], list[EvaluationQuery]]:
    """Odczytaj stały zestaw dokumentów i ręczne oceny trafności."""
    data = json.loads(path.read_text(encoding="utf-8"))
    documents = frozenset(data["documents"])
    queries = [
        EvaluationQuery(entry["query"], entry["language"], frozenset(entry["relevant"]))
        for entry in data["queries"]
    ]
    for query in queries:
        if (not query.query.strip() or query.language not in config.SUPPORTED_LANGUAGES
                or not query.relevant or not query.relevant <= documents):
            raise ValueError(f"Niepoprawna definicja zapytania ewaluacyjnego „{query.query}”.")
    return documents, queries


def _sample_documents(names: Collection[str]) -> list[Document]:
    docs = []
    for name, data in iter_sample_files():
        if name in names:
            parsed = parse_file(name, data)
            docs.append(Document(
                id=name, name=name, text=parsed.text, source_type=parsed.source_type,
                language=detect_language(parsed.text), size_bytes=len(data),
                num_pages=parsed.num_pages, content_hash=compute_hash(data),
                metadata=parsed.metadata,
            ))
    if missing := set(names) - {doc.name for doc in docs}:
        raise ValueError(f"Brak plików korpusu ewaluacyjnego: {', '.join(sorted(missing))}.")
    return docs


def evaluate(
    engines: Mapping[str, SearchEngine], documents: Sequence[Document],
    queries: Sequence[EvaluationQuery], k: int,
) -> pd.DataFrame:
    """Zwróć osobny wiersz metryk dla każdej pary metody i zapytania."""
    if k < 1:
        raise ValueError("Liczba pozycji k musi być dodatnia.")
    rows = []
    for method, engine in engines.items():
        engine.rebuild(documents)
        for query in queries:
            ranking = [hit.doc_name for hit in engine.search(query.query, top_k=k)]
            metrics = score_ranking(ranking, query.relevant, k)
            rows.append({"method": method, "language": query.language, "query": query.query,
                         **asdict(metrics)})
    return pd.DataFrame(rows, columns=["method", "language", "query", *_METRICS])


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Porównaj trzy metody na korpusie przykładowym.")
    parser.add_argument(
        "--top-k", type=int, default=3, help="Liczba ocenianych pozycji (domyślnie 3)",
    )
    parser.add_argument("--details", action="store_true", help="Pokaż też wyniki każdego zapytania")
    args = parser.parse_args(argv)
    if args.top_k < 1:
        parser.error("--top-k musi być dodatnie.")
    k = args.top_k
    try:
        names, queries = load_dataset()
        engines = (KeywordSearchEngine(), TfidfSearchEngine(), SemanticSearchEngine())
        results = evaluate({engine.name: engine for engine in engines},
                           _sample_documents(names), queries, k)
    except (OSError, ValueError, SemanticSearchError) as exc:
        parser.error(str(exc))

    columns = dict(zip(_METRICS, (f"P@{k}", f"Recall@{k}", f"MRR@{k}", f"nDCG@{k}"), strict=True))
    summary = results.groupby("method", sort=False)[list(_METRICS)].mean().rename(columns=columns)
    print(f"Średnie dla {len(queries)} zapytań i {len(names)} dokumentów")
    print(summary.to_string(float_format=lambda value: f"{value:.4f}"))
    if args.details:
        print()
        print(results.rename(columns=columns).to_string(
            index=False, float_format=lambda value: f"{value:.4f}",
        ))


if __name__ == "__main__":
    main()
