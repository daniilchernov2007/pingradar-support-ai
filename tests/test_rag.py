from pathlib import Path

from app.rag.chunker import Chunk, load_and_chunk_directory
from app.rag.retriever import HybridRetriever

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge"


class FakeEmbeddingClient:
    """Простой детерминированный эмбеддер для проверки семантического поиска в юнит-тестах."""

    def _encode(self, text: str) -> list[float]:
        low = text.lower()
        return [
            1.0 if any(w in low for w in ("pro", "прошк", "290", "тариф", "стоим")) else 0.0,
            1.0 if any(w in low for w in ("dmarc", "spf", "dkim", "почт", "спам")) else 0.0,
            1.0 if any(w in low for w in ("ssl", "tls", "сертификат")) else 0.0,
        ]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._encode(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._encode(text)


def test_load_and_chunk_knowledge_dir() -> None:
    chunks = load_and_chunk_directory(KNOWLEDGE_DIR)
    assert len(chunks) >= 10
    sources = {c.source for c in chunks}
    assert {"pricing.md", "tools.md", "troubleshooting.md", "faq.md"} <= sources


def test_bm25_finds_exact_technical_terms() -> None:
    chunks = load_and_chunk_directory(KNOWLEDGE_DIR)
    retriever = HybridRetriever(chunks=chunks, embedding_client=None)

    results = retriever.search("Как исправить ошибку DMARC и SPF?", top_k=3)

    assert len(results) > 0
    assert results[0].chunk.source == "troubleshooting.md"
    assert "DMARC" in results[0].chunk.content


def test_hybrid_rrf_combines_bm25_and_semantic_embeddings() -> None:
    chunks = [
        Chunk(
            id="pricing.md#0",
            source="pricing.md",
            section="Тариф Pro",
            content="Тариф Pro стоит 290 рублей в месяц, до 30 мониторов.",
            content_hash="h1",
        ),
        Chunk(
            id="troubleshooting.md#0",
            source="troubleshooting.md",
            section="Почта",
            content="Настройте SPF и DMARC, чтобы письма не попадали в спам.",
            content_hash="h2",
        ),
    ]
    retriever = HybridRetriever(chunks=chunks, embedding_client=FakeEmbeddingClient())
    assert retriever.has_vectors is True

    # Запрос сленгом ("прошка"), которого нет дословно в документе — вытаскивается вектором!
    results = retriever.search("Сколько стоит прошка?", top_k=1)
    assert len(results) == 1
    assert results[0].chunk.source == "pricing.md"


def test_local_fallback_finds_pricing_for_russian_slang_without_embeddings() -> None:
    chunks = load_and_chunk_directory(KNOWLEDGE_DIR)
    retriever = HybridRetriever(chunks=chunks, embedding_client=None)

    results = retriever.search("Сколько стоит прошка и можно ли оплатить СБП?", top_k=3)

    assert len(results) > 0
    combined = "\n".join(r.chunk.content for r in results)
    assert "290" in combined
    assert "СБП" in combined
