import hashlib
import json
import logging
from pathlib import Path
from typing import Protocol

from langchain_gigachat import GigaChatEmbeddings

from app.config import Settings

logger = logging.getLogger(__name__)


class EmbeddingClient(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class GigaChatEmbeddingClient:
    """Обёртка над GigaChatEmbeddings с локальным JSON-кэшем по хэшу текста."""

    def __init__(self, settings: Settings, cache_path: Path | None = None) -> None:
        self._model = "Embeddings"
        self._cache_path = cache_path or Path(".cache/embeddings.json")
        self._embedder = GigaChatEmbeddings(
            credentials=settings.gigachat_credentials.get_secret_value(),
            scope=settings.gigachat_scope,
            verify_ssl_certs=settings.gigachat_verify_ssl_certs,
            timeout=settings.llm_timeout_seconds,
        )
        self._cache: dict[str, list[float]] = self._load_cache()

    def _key(self, text: str) -> str:
        raw = f"{self._model}:{text}".encode()
        return hashlib.sha256(raw).hexdigest()

    def _load_cache(self) -> dict[str, list[float]]:
        if not self._cache_path.exists():
            return {}
        try:
            data = json.loads(self._cache_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception as exc:
            logger.warning("Failed to load embeddings cache: %s", exc)
        return {}

    def _save_cache(self) -> None:
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            self._cache_path.write_text(
                json.dumps(self._cache),
                encoding="utf-8",
            )
        except Exception as exc:
            logger.warning("Failed to save embeddings cache: %s", exc)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        missing_texts: list[str] = []
        missing_keys: list[str] = []
        keys = [self._key(t) for t in texts]

        for text, key in zip(texts, keys, strict=True):
            if key not in self._cache:
                missing_texts.append(text)
                missing_keys.append(key)

        if missing_texts:
            vectors = self._embedder.embed_documents(missing_texts)
            for key, vec in zip(missing_keys, vectors, strict=True):
                self._cache[key] = vec
            self._save_cache()

        return [self._cache[k] for k in keys]

    def embed_query(self, text: str) -> list[float]:
        return self._embedder.embed_query(text)
