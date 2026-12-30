"""Wyszukiwanie według podobieństwa cosinusowego wektorów TF-IDF."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from threading import RLock

from scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer

from edt.config import DEFAULT_TOP_K, SUPPORTED_LANGUAGES
from edt.models import Document, SearchResult
from edt.search.analyzer import Analyzer, Token
from edt.search.snippets import match_context


def _preanalyzed(terms: list[str]) -> list[str]:
    """Przekaż do wektoryzatora lematy obliczone z językiem dokumentu."""
    return terms


@dataclass(slots=True)
class _Index:
    docs: list[Document]
    tokens: list[tuple[Token, ...]]
    vectorizer: TfidfVectorizer
    matrix: csr_matrix
    terms: tuple[str, ...]


class TfidfSearchEngine:
    name = "tfidf"
    label = "TF-IDF"

    def __init__(self, analyzer: Analyzer | None = None) -> None:
        self._analyzer = analyzer if analyzer is not None else Analyzer()
        self._docs: dict[str, Document] = {}
        self._index: _Index | None = None
        self._dirty = False
        self._lock = RLock()

    def rebuild(self, docs: Sequence[Document]) -> None:
        """Zastąp korpus i odłóż wektoryzację do pierwszego zapytania."""
        with self._lock:
            self._docs = {doc.id: doc for doc in docs}
            self._invalidate()

    def _invalidate(self) -> None:
        self._index = None
        self._dirty = True

    def add_document(self, doc: Document) -> None:
        """Uwzględnij nowy lub zastępowany dokument przy kolejnym zapytaniu."""
        with self._lock:
            self._docs[doc.id] = doc
            self._invalidate()

    def remove_document(self, doc_id: str) -> None:
        """Pomiń dokument przy następnej wektoryzacji."""
        with self._lock:
            if self._docs.pop(doc_id, None) is not None:
                self._invalidate()

    def _fit(self) -> _Index | None:
        docs = list(self._docs.values())
        tokens = [tuple(self._analyzer.tokens(doc.text, doc.language)) for doc in docs]
        corpus = [[token.term for token in row if not token.is_stopword] for row in tokens]
        if not any(corpus):
            return None
        vectorizer = TfidfVectorizer(
            analyzer=_preanalyzed, min_df=1, max_df=1.0, sublinear_tf=True, norm="l2"
        )
        matrix = vectorizer.fit_transform(corpus)
        return _Index(docs, tokens, vectorizer, matrix, tuple(vectorizer.get_feature_names_out()))

    def search(
        self, query: str, top_k: int = DEFAULT_TOP_K, doc_filter: Collection[str] | None = None
    ) -> list[SearchResult]:
        """Policz cosinus, wkład termów i kontekst dla najlepiej dopasowanych dokumentów."""
        if top_k <= 0 or not query.strip() or (doc_filter is not None and not doc_filter):
            return []
        parsed = self._analyzer.parse_query(query)
        query_text = " ".join(clause.text for group in parsed.alternatives for clause in group)
        if not query_text:
            return []
        allowed = set(doc_filter) if doc_filter is not None else None
        with self._lock:
            if self._dirty:
                self._index = self._fit()
                self._dirty = False
            if self._index is None:
                return []
            return self._rank(query_text, top_k, allowed, self._index)

    def _rank(
        self, query: str, top_k: int, allowed: set[str] | None, index: _Index
    ) -> list[SearchResult]:
        # Wektory L2 pozwalają policzyć cosinus przez iloczyn skalarny.
        groups: dict[str, list[int]] = defaultdict(list)
        for row, doc in enumerate(index.docs):
            if allowed is None or doc.id in allowed:
                lang = doc.language if doc.language in SUPPORTED_LANGUAGES else "unknown"
                groups[lang].append(row)

        query_weights: dict[str, dict[int, float]] = {}
        scored: list[tuple[float, int, str]] = []
        for lang, rows in groups.items():
            query_terms = self._analyzer.analyze(query, lang)
            vector = index.vectorizer.transform([query_terms])
            if not vector.nnz:
                continue
            query_weights[lang] = dict(zip(vector.indices, vector.data, strict=True))
            scores = (index.matrix[rows] @ vector.T).toarray().ravel()
            scored.extend(
                (min(1.0, float(score)), row, lang)
                for score, row in zip(scores, rows, strict=True) if score > 0
            )
        scored.sort(key=lambda hit: (-hit[0], index.docs[hit[1]].name, index.docs[hit[1]].id))

        results = []
        for rank, (score, row, lang) in enumerate(scored[:top_k], 1):
            doc = index.docs[row]
            vector = index.matrix[row]
            weights = {
                index.terms[column]: float(weight * query_weights[lang][column])
                for column, weight in zip(vector.indices, vector.data, strict=True)
                if column in query_weights[lang]
            }
            terms = sorted(weights, key=lambda term: (-weights[term], term))
            tokens = index.tokens[row]
            snippet, highlights, forms = match_context(
                doc.text, tokens,
                {i: weights[token.term] for i, token in enumerate(tokens)
                 if not token.is_stopword and token.term in weights},
            )
            results.append(SearchResult(
                doc.id, doc.name, score, rank, self.name, snippet, highlights,
                details={"term_weights": {term: weights[term] for term in terms},
                         "matched_terms": terms, "highlight_terms": forms},
            ))
        return results
