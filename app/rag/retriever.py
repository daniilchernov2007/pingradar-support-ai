import logging
import math
import re
from collections import Counter
from dataclasses import dataclass

import numpy as np
from rank_bm25 import BM25Okapi

from app.rag.chunker import Chunk
from app.rag.embeddings import EmbeddingClient

logger = logging.getLogger(__name__)

TOKEN_RE = re.compile(r"[a-zA-Zа-яА-ЯёЁ0-9_.-]+")

# Короткий словарь сленга/синонимов пользователей PINGRADAR для расширения запроса.
QUERY_SYNONYMS: dict[str, str] = {
    "прошка": "тариф pro 290",
    "прошку": "тариф pro 290",
    "прошки": "тариф pro 290",
    "про": "тариф pro",
    "студия": "тариф студия studio 990",
    "бесплатный": "тариф free 0",
    "бесплатно": "тариф free 0",
    "цены": "тарифы free pro студия стоимость",
    "цена": "тарифы free pro студия стоимость",
    "стоит": "тарифы стоимость цена",
    "оплатить": "оплата сбп юkassa карты stars",
    "спам": "почта mail dns spf dkim dmarc",
    "сертификат": "ssl tls домен",
    "индексация": "seo noindex robots.txt",
    "фид": "yml xml валидатор",
}


def tokenize(text: str) -> list[str]:
    return [tok.lower() for tok in TOKEN_RE.findall(text)]


def expand_query(query: str) -> str:
    tokens = tokenize(query)
    extras = [QUERY_SYNONYMS[t] for t in tokens if t in QUERY_SYNONYMS]
    if not extras:
        return query
    return f"{query} {' '.join(extras)}"


def _char_ngrams(text: str, n: int = 3) -> Counter[str]:
    cleaned = re.sub(r"\s+", " ", text.lower()).strip()
    if len(cleaned) < n:
        return Counter({cleaned: 1}) if cleaned else Counter()
    return Counter(cleaned[i : i + n] for i in range(len(cleaned) - n + 1))


class _LocalNgramIndex:
    """Лёгкий локальный TF-IDF по 3-граммам символов (ловит русскую морфологию без API)."""

    def __init__(self, texts: list[str]) -> None:
        doc_counters = [_char_ngrams(t) for t in texts]
        n_docs = len(texts)
        df: Counter[str] = Counter()
        for c in doc_counters:
            df.update(c.keys())

        self._idf: dict[str, float] = {
            gram: math.log((1 + n_docs) / (1 + freq)) + 1.0 for gram, freq in df.items()
        }
        self._doc_vecs: list[dict[str, float]] = []
        self._doc_norms: list[float] = []
        for c in doc_counters:
            vec = {g: cnt * self._idf[g] for g, cnt in c.items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self._doc_vecs.append(vec)
            self._doc_norms.append(norm)

    def scores(self, query: str) -> np.ndarray:
        q_counts = _char_ngrams(query)
        q_vec = {g: cnt * self._idf[g] for g, cnt in q_counts.items() if g in self._idf}
        q_norm = math.sqrt(sum(v * v for v in q_vec.values()))
        if q_norm == 0:
            return np.zeros(len(self._doc_vecs), dtype=np.float32)

        out = np.zeros(len(self._doc_vecs), dtype=np.float32)
        for i, (d_vec, d_norm) in enumerate(zip(self._doc_vecs, self._doc_norms, strict=True)):
            dot = sum(val * d_vec.get(g, 0.0) for g, val in q_vec.items())
            out[i] = dot / (q_norm * d_norm)
        return out


@dataclass(frozen=True, slots=True)
class RetrievedChunk:
    chunk: Chunk
    score: float


class HybridRetriever:
    """Гибридный ретривер: BM25 + Embeddings (или локальный char n-gram fallback) через RRF."""

    def __init__(
        self,
        chunks: list[Chunk],
        embedding_client: EmbeddingClient | None = None,
        rrf_k: int = 60,
    ) -> None:
        self._chunks = chunks
        self._rrf_k = rrf_k
        self._embedding_client = embedding_client
        self._bm25 = BM25Okapi([tokenize(c.content) for c in chunks]) if chunks else None
        self._ngram_index = _LocalNgramIndex([c.content for c in chunks]) if chunks else None
        self._doc_matrix: np.ndarray | None = None

        if chunks and embedding_client is not None:
            try:
                vecs = embedding_client.embed_documents([c.content for c in chunks])
                mat = np.asarray(vecs, dtype=np.float32)
                norms = np.linalg.norm(mat, axis=1, keepdims=True)
                norms = np.where(norms == 0, 1.0, norms)
                self._doc_matrix = mat / norms
            except Exception as exc:
                logger.warning(
                    "Embeddings indexing failed, falling back to BM25 + char n-gram: %s",
                    exc,
                )
                self._doc_matrix = None

    @property
    def has_vectors(self) -> bool:
        return self._doc_matrix is not None

    def _add_ranking(self, rrf_scores: dict[int, float], scores: np.ndarray) -> None:
        order = np.argsort(scores)[::-1]
        for rank, idx in enumerate(order, start=1):
            if scores[idx] > 0:
                rrf_scores[int(idx)] = rrf_scores.get(int(idx), 0.0) + 1.0 / (self._rrf_k + rank)

    def search(self, query: str, top_k: int = 4) -> list[RetrievedChunk]:
        if not self._chunks or self._bm25 is None:
            return []

        expanded = expand_query(query)
        rrf_scores: dict[int, float] = {}

        # 1. BM25 ranking (точные слова + расширение синонимами)
        query_tokens = tokenize(expanded)
        if query_tokens:
            self._add_ranking(rrf_scores, np.asarray(self._bm25.get_scores(query_tokens)))

        # 2. Векторный поиск (GigaChat Embeddings) или локальный char n-gram fallback
        used_embeddings = False
        if self._doc_matrix is not None and self._embedding_client is not None:
            try:
                q_vec = np.asarray(self._embedding_client.embed_query(query), dtype=np.float32)
                q_norm = float(np.linalg.norm(q_vec))
                if q_norm > 0:
                    self._add_ranking(rrf_scores, self._doc_matrix @ (q_vec / q_norm))
                    used_embeddings = True
            except Exception as exc:
                logger.warning("Vector query failed, falling back to local n-grams: %s", exc)

        if not used_embeddings and self._ngram_index is not None:
            self._add_ranking(rrf_scores, self._ngram_index.scores(expanded))

        ranked_indices = sorted(rrf_scores.items(), key=lambda item: item[1], reverse=True)[:top_k]
        return [
            RetrievedChunk(chunk=self._chunks[idx], score=score)
            for idx, score in ranked_indices
        ]
