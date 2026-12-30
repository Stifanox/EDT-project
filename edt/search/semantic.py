"""Wielojęzyczne wyszukiwanie po fragmentach dokumentów i cache embeddingów."""

from __future__ import annotations

import logging
import os
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from typing import Protocol
from zipfile import BadZipFile

import numpy as np
from numpy.typing import ArrayLike, NDArray

from edt import config
from edt.models import Document, SearchResult, compute_hash
from edt.search.analyzer import Analyzer
from edt.search.chunking import Chunk, chunk_spans, chunk_text

_LOGGER = logging.getLogger(__name__)
_CACHE_VERSION = "1"
_MODEL_LOCK = RLock()


class Encoder(Protocol):
    """Minimalne API właściwego modelu i enkodera wstrzykiwanego w testach."""

    def encode(self, texts: Sequence[str], *, normalize_embeddings: bool) -> ArrayLike: ...


class SemanticSearchError(RuntimeError):
    """Model semantyczny nie mógł wykonać zapytania."""


class _ModelEncoder:
    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name)
        self._lock = RLock()

    def encode(self, texts: Sequence[str], *, normalize_embeddings: bool) -> ArrayLike:
        with self._lock:
            return self._model.encode(
                list(texts), normalize_embeddings=normalize_embeddings, show_progress_bar=False
            )

    def chunks(self, text: str) -> tuple[Chunk, ...]:
        tokenizer = self._model.tokenizer
        if not tokenizer.is_fast:
            return chunk_text(text)
        with self._lock:
            encoded = tokenizer(
                text, add_special_tokens=False, return_offsets_mapping=True, verbose=False
            )
        spans = [(start, end) for start, end in encoded["offset_mapping"] if end > start]
        # Zostaw cztery tokeny na różnicę tokenizacji po przecięciu słowa na granicy.
        size = max(1, self._model.max_seq_length - tokenizer.num_special_tokens_to_add() - 4)
        return chunk_spans(spans, size, size // 4)


_MODELS: dict[str, _ModelEncoder] = {}


def _load_encoder(model_name: str) -> _ModelEncoder:
    with _MODEL_LOCK:
        if model_name not in _MODELS:
            _MODELS[model_name] = _ModelEncoder(model_name)
        return _MODELS[model_name]


@dataclass(frozen=True, slots=True)
class _DocumentEmbedding:
    chunks: tuple[Chunk, ...]
    vectors: NDArray[np.float32]


class SemanticSearchEngine:
    name = "semantic"
    label = "Semantyczne"

    def __init__(
        self, *, model_name: str | None = None, cache_dir: Path | None = None,
        min_similarity: float = 0.2, encoder: Encoder | None = None,
    ) -> None:
        if not 0.0 <= min_similarity <= 1.0:
            raise ValueError("Próg podobieństwa musi należeć do zakresu [0, 1].")
        self._model_name = model_name if model_name is not None else config.SEMANTIC_MODEL_NAME
        self._cache_dir = cache_dir if cache_dir is not None else config.CACHE_DIR / "embeddings"
        self._encoder = encoder
        self._min_similarity = min_similarity
        self._docs: dict[str, Document] = {}
        self._embeddings: dict[str, _DocumentEmbedding] = {}
        self._analyzer = Analyzer()
        self._lock = RLock()

    def rebuild(self, docs: Sequence[Document]) -> None:
        """Zastąp korpus i zachowaj gotowe wektory niezmienionych tekstów."""
        with self._lock:
            current = {doc.id: doc for doc in docs}
            self._embeddings = {
                doc_id: embedding for doc_id, embedding in self._embeddings.items()
                if doc_id in current and self._same_text(self._docs[doc_id], current[doc_id])
            }
            self._docs = current

    @staticmethod
    def _same_text(first: Document, second: Document) -> bool:
        return first.content_hash == second.content_hash and first.text == second.text

    def add_document(self, doc: Document) -> None:
        """Zarejestruj dokument do zakodowania podczas pierwszego wyszukiwania."""
        with self._lock:
            previous = self._docs.get(doc.id)
            if previous is not None and not self._same_text(previous, doc):
                self._embeddings.pop(doc.id, None)
            self._docs[doc.id] = doc

    def remove_document(self, doc_id: str) -> None:
        """Usuń dokument z korpusu i zwolnij jego wektory z pamięci."""
        with self._lock:
            self._docs.pop(doc_id, None)
            self._embeddings.pop(doc_id, None)

    def _cache_path(self, doc: Document) -> Path:
        kind = "transformer" if self._encoder is None else "custom"
        key = compute_hash(
            "\0".join((_CACHE_VERSION, kind, self._model_name, doc.content_hash, doc.text))
            .encode("utf-8")
        )
        return self._cache_dir / f"{key}.npz"

    @staticmethod
    def _read_cache(path: Path, text_length: int, dimensions: int) -> _DocumentEmbedding | None:
        try:
            with np.load(path, allow_pickle=False) as data:
                spans = data["spans"]
                vectors = data["vectors"]
            if (
                spans.ndim == 2 and spans.shape[1] == 2 and spans.dtype.kind in "iu"
                and len(spans) > 0 and vectors.shape == (len(spans), dimensions)
                and vectors.dtype == np.float32 and np.isfinite(vectors).all()
                and ((spans[:, 0] >= 0) & (spans[:, 0] < spans[:, 1])
                     & (spans[:, 1] <= text_length)).all()
            ):
                return _DocumentEmbedding(
                    tuple(Chunk(int(start), int(end)) for start, end in spans), vectors
                )
        except (OSError, EOFError, ValueError, KeyError, TypeError, BadZipFile):
            pass
        return None

    @staticmethod
    def _write_cache(path: Path, entry: _DocumentEmbedding) -> None:
        temporary = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=path.parent, suffix=".npz", delete=False) as file:
                temporary = Path(file.name)
                spans = [(chunk.start, chunk.end) for chunk in entry.chunks]
                np.savez(file, spans=spans, vectors=entry.vectors)
            os.replace(temporary, path)
        except OSError:
            _LOGGER.warning("Nie udało się zapisać cache embeddingów: %s", path, exc_info=True)
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    _LOGGER.debug("Nie udało się usunąć pliku %s", temporary, exc_info=True)

    @staticmethod
    def _encode(encoder: Encoder, texts: Sequence[str]) -> NDArray[np.float32]:
        vectors = np.asarray(encoder.encode(texts, normalize_embeddings=True), dtype=np.float32)
        if (vectors.ndim != 2 or vectors.shape[0] != len(texts) or not vectors.shape[1]
                or not np.isfinite(vectors).all()):
            raise ValueError("Enkoder zwrócił niepoprawne wektory.")
        lengths = np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors / np.where(lengths > 0, lengths, np.float32(1))

    def _embed_document(
        self, doc: Document, encoder: Encoder, dimensions: int
    ) -> _DocumentEmbedding | None:
        if doc.id in self._embeddings:
            return self._embeddings[doc.id]
        path = self._cache_path(doc)
        entry = self._read_cache(path, len(doc.text), dimensions)
        if entry is None:
            chunks = encoder.chunks(doc.text) if isinstance(encoder, _ModelEncoder) else (
                chunk_text(doc.text)
            )
            if not chunks:
                return None
            vectors = self._encode(encoder, [doc.text[chunk.start:chunk.end] for chunk in chunks])
            if vectors.shape[1] != dimensions:
                raise ValueError("Enkoder zwrócił różne wymiary zapytania i dokumentu.")
            entry = _DocumentEmbedding(chunks, vectors)
            self._write_cache(path, entry)
        self._embeddings[doc.id] = entry
        return entry

    def search(
        self, query: str, top_k: int = config.DEFAULT_TOP_K,
        doc_filter: Collection[str] | None = None,
    ) -> list[SearchResult]:
        """Posortuj dokumenty według najlepszego cosinusa pojedynczego fragmentu."""
        query = query.strip()
        if not query or top_k <= 0 or (doc_filter is not None and not doc_filter):
            return []
        allowed = set(doc_filter) if doc_filter is not None else None
        with self._lock:
            docs = [doc for doc in self._docs.values()
                    if (allowed is None or doc.id in allowed) and doc.text.strip()]
            if not docs:
                return []
            try:
                encoder = self._encoder if self._encoder is not None else (
                    _load_encoder(self._model_name)
                )
                # Model zdań lepiej rozpoznaje pojedyncze słowo zapisane jak zdanie.
                model_query = query[0].upper() + query[1:] + "." if (
                    self._encoder is None and query.isalpha()
                ) else query
                query_vector = self._encode(encoder, [model_query])[0]
                scored = []
                for doc in docs:
                    entry = self._embed_document(doc, encoder, len(query_vector))
                    if entry is None:
                        continue
                    scores = entry.vectors @ query_vector
                    best = int(scores.argmax())
                    score = min(1.0, float(scores[best]))
                    if score > 0 and score >= self._min_similarity:
                        scored.append((score, doc, entry.chunks[best], best))
            except Exception as exc:
                if self._encoder is not None:
                    raise
                _LOGGER.warning("Nie udało się wykonać wyszukiwania semantycznego.", exc_info=True)
                raise SemanticSearchError(
                    f"Model semantyczny „{self._model_name}” jest niedostępny. "
                    "Sprawdź połączenie przy pierwszym użyciu lub instalację modelu."
                ) from exc

            scored.sort(key=lambda hit: (-hit[0], hit[1].name, hit[1].id))
            results = []
            for rank, (score, doc, chunk, index) in enumerate(scored[:top_k], 1):
                snippet = doc.text[chunk.start:chunk.end]
                terms = set(self._analyzer.analyze(query, doc.language))
                matches = [token for token in self._analyzer.tokens(snippet, doc.language)
                           if not token.is_stopword and token.term in terms]
                results.append(SearchResult(
                    doc.id, doc.name, score, rank, self.name, snippet,
                    tuple((token.start, token.end) for token in matches),
                    details={"chunk_index": index, "chunk_start": chunk.start,
                             "chunk_end": chunk.end, "highlight_terms": list(dict.fromkeys(
                                 snippet[token.start:token.end].lower() for token in matches
                             ))},
                ))
            return results
