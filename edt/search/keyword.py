"""Wyszukiwanie po indeksie odwróconym z frazami i rankingiem BM25."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from math import log1p
from threading import RLock

from edt.config import DEFAULT_TOP_K, SUPPORTED_LANGUAGES
from edt.models import Document, SearchResult
from edt.search.analyzer import Analyzer, Token
from edt.search.snippets import match_context


@dataclass(frozen=True, slots=True)
class _IndexedDocument:
    document: Document
    tokens: tuple[Token, ...]
    terms: frozenset[str]
    language: str


class KeywordSearchEngine:
    name = "keyword"
    label = "Słowa kluczowe"

    def __init__(self, analyzer: Analyzer | None = None) -> None:
        self._analyzer = analyzer if analyzer is not None else Analyzer()
        self._docs: dict[str, _IndexedDocument] = {}
        self._postings: dict[str, dict[str, list[int]]] = defaultdict(dict)
        self._total_length = 0
        self._lock = RLock()

    def rebuild(self, docs: Sequence[Document]) -> None:
        """Zastąp indeks pełną listą dokumentów, w tym po ponownym uruchomieniu."""
        replacement = KeywordSearchEngine(self._analyzer)
        for doc in docs:
            replacement.add_document(doc)
        with self._lock:
            self._docs = replacement._docs
            self._postings = replacement._postings
            self._total_length = replacement._total_length

    def add_document(self, doc: Document) -> None:
        """Dodaj lub zastąp dokument bez przebudowy pozostałych pozycji."""
        lang = doc.language if doc.language in SUPPORTED_LANGUAGES else "unknown"
        tokens = tuple(self._analyzer.tokens(doc.text, lang))
        positions: dict[str, list[int]] = defaultdict(list)
        for index, token in enumerate(tokens):
            positions[token.term].append(index)
        with self._lock:
            self.remove_document(doc.id)
            self._docs[doc.id] = _IndexedDocument(doc, tokens, frozenset(positions), lang)
            for term, indexes in positions.items():
                self._postings[term][doc.id] = indexes
            self._total_length += len(tokens)

    def remove_document(self, doc_id: str) -> None:
        """Usuń dokument i jego pozycje w indeksie."""
        with self._lock:
            indexed = self._docs.pop(doc_id, None)
            if indexed is None:
                return
            self._total_length -= len(indexed.tokens)
            for term in indexed.terms:
                del self._postings[term][doc_id]
                if not self._postings[term]:
                    del self._postings[term]

    def _matching_positions(
        self, terms: tuple[str, ...], candidates: Collection[str] | None
    ) -> dict[str, set[int]]:
        postings = [self._postings.get(term, {}) for term in terms]
        smallest = min(postings, key=len)
        matches: dict[str, set[int]] = {}
        for doc_id in smallest:
            if candidates is not None and doc_id not in candidates:
                continue
            if not all(doc_id in posting for posting in postings):
                continue
            first, *rest = (posting[doc_id] for posting in postings)
            if not rest:
                matches[doc_id] = set(first)
                continue
            next_positions = [set(positions) for positions in rest]
            hits = {
                index + step
                for index in first
                if all(index + step in positions
                       for step, positions in enumerate(next_positions, start=1))
                for step in range(len(terms))
            }
            if hits:
                matches[doc_id] = hits
        return matches

    def _matches(
        self, query: str, doc_filter: set[str] | None
    ) -> dict[str, set[int]]:
        matches: dict[str, set[int]] = defaultdict(set)
        parsed = self._analyzer.parse_query(query)
        for lang in (*SUPPORTED_LANGUAGES, "unknown"):
            for group in parsed.alternatives:
                clauses = []
                for clause in group:
                    terms = tuple(
                        token.term for token in self._analyzer.tokens(clause.text, lang)
                        if clause.phrase or not token.is_stopword
                    )
                    if terms:
                        clauses.append(terms)
                group_matches: dict[str, set[int]] | None = None
                for terms in clauses:
                    candidates = doc_filter if group_matches is None else group_matches
                    clause_matches = self._matching_positions(terms, candidates)
                    if group_matches is None:
                        group_matches = {
                            doc_id: hits for doc_id, hits in clause_matches.items()
                            if self._docs[doc_id].language == lang
                        }
                    else:
                        group_matches = {
                            doc_id: group_matches[doc_id] | hits
                            for doc_id, hits in clause_matches.items()
                        }
                    if not group_matches:
                        break
                for doc_id, hits in (group_matches or {}).items():
                    matches[doc_id].update(hits)
        return matches

    def _bm25(self, term: str, doc_id: str, avg_length: float) -> float:
        postings = self._postings[term]
        tf = len(postings[doc_id])
        df = len(postings)
        idf = log1p((len(self._docs) - df + 0.5) / (df + 0.5))
        k1, b = 1.2, 0.75
        length_ratio = len(self._docs[doc_id].tokens) / avg_length
        return idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * length_ratio))

    def search(
        self, query: str, top_k: int = DEFAULT_TOP_K, doc_filter: Collection[str] | None = None
    ) -> list[SearchResult]:
        """Dopasuj warunki logiczne i posortuj znalezione dokumenty według BM25."""
        if top_k <= 0 or not query.strip() or (doc_filter is not None and not doc_filter):
            return []
        allowed = set(doc_filter) if doc_filter is not None else None
        with self._lock:
            matches = self._matches(query, allowed)
            if not matches:
                return []
            avg_length = self._total_length / len(self._docs)
            scored = []
            for doc_id, hits in matches.items():
                indexed = self._docs[doc_id]
                terms = sorted({indexed.tokens[index].term for index in hits})
                score = sum(self._bm25(term, doc_id, avg_length) for term in terms)
                scored.append((score, indexed.document.name, doc_id, terms))
            scored.sort(key=lambda hit: (-hit[0], hit[1], hit[2]))
            results = []
            for rank, (score, name, doc_id, terms) in enumerate(scored[:top_k], 1):
                indexed = self._docs[doc_id]
                snippet, highlights, forms = match_context(
                    indexed.document.text, indexed.tokens,
                    dict.fromkeys(matches[doc_id], 1.0),
                )
                counts = {term: len(self._postings[term][doc_id]) for term in terms}
                results.append(SearchResult(
                    doc_id, name, score, rank, self.name, snippet, highlights,
                    details={"matched_terms": terms, "term_counts": counts,
                             "highlight_terms": forms},
                ))
            return results
