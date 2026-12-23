from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "dev"
    port: int = 8090

    gigachat_credentials: SecretStr = SecretStr("")
    gigachat_scope: str = "GIGACHAT_API_PERS"
    gigachat_model: str = ""
    gigachat_models: str = "GigaChat-3-Ultra,GigaChat-2-Max,GigaChat-2-Pro,GigaChat-2"
    gigachat_verify_ssl_certs: bool = False
    llm_timeout_seconds: float = 20.0
    llm_max_retries: int = 1
    model_cooldown_seconds: float = 900.0
    min_confidence: float = 0.65
    max_ai_turns: int = 3
    rag_top_k: int = 4
    knowledge_dir: str = "knowledge"

    pingradar_backend_url: str = "http://backend:8080"
    tool_timeout_seconds: float = 12.0
    max_tool_calls: int = 3

    internal_api_token: SecretStr = SecretStr("")

    # Опциональный трейсинг в Langfuse Cloud (0 МБ RAM на VPS)
    langfuse_public_key: SecretStr = SecretStr("")
    langfuse_secret_key: SecretStr = SecretStr("")
    langfuse_host: str = "https://cloud.langfuse.com"

    @property
    def is_llm_configured(self) -> bool:
        return bool(self.gigachat_credentials.get_secret_value().strip())

    @property
    def is_langfuse_configured(self) -> bool:
        return bool(
            self.langfuse_public_key.get_secret_value().strip()
            and self.langfuse_secret_key.get_secret_value().strip()
        )

    @property
    def model_chain(self) -> list[str]:
        models = [m.strip() for m in self.gigachat_models.split(",") if m.strip()]
        primary = self.gigachat_model.strip()
        if primary and primary not in models:
            models.insert(0, primary)
        return models or ["GigaChat-2"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
