import asyncio
import logging
import time
from collections.abc import Callable
from typing import Any, Protocol

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_gigachat import GigaChat

from app.config import Settings
from app.llm.prompts import SYSTEM_PROMPT
from app.schemas import LLMDecision, SupportReplyRequest

logger = logging.getLogger(__name__)


class SupportLLMClient(Protocol):
    async def generate_decision(
        self,
        request: SupportReplyRequest,
        rag_context: str = "",
    ) -> tuple[LLMDecision, str]: ...


def build_langchain_messages(
    request: SupportReplyRequest,
    rag_context: str = "",
) -> list[BaseMessage]:
    user_context = f"Контекст пользователя: тариф={request.user_plan}"
    if request.user_name:
        user_context += f", имя={request.user_name}"

    system_parts = [SYSTEM_PROMPT, user_context]
    if rag_context.strip():
        system_parts.append(f"=== База знаний PINGRADAR ===\n{rag_context.strip()}")

    messages: list[BaseMessage] = [SystemMessage(content="\n\n".join(system_parts))]
    for msg in request.messages:
        if msg.role == "user":
            messages.append(HumanMessage(content=msg.content))
        else:
            messages.append(AIMessage(content=msg.content))
    return messages


class GigaChatSupportClient:
    """Клиент GigaChat с Structured Output и автоматическим Fallback Chain по моделям."""

    def __init__(
        self,
        settings: Settings,
        runner_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self._settings = settings
        self._models = settings.model_chain
        self._timeout = settings.llm_timeout_seconds
        self._cooldown_seconds = settings.model_cooldown_seconds
        self._cooldown_until: dict[str, float] = {}
        self._runner_factory = runner_factory or self._default_runner_factory
        self._runners: dict[str, Any] = {}

    def _default_runner_factory(self, model_name: str) -> Any:
        llm = GigaChat(
            credentials=self._settings.gigachat_credentials.get_secret_value(),
            scope=self._settings.gigachat_scope,
            model=model_name,
            verify_ssl_certs=self._settings.gigachat_verify_ssl_certs,
            timeout=self._timeout,
            temperature=0.1,
        )
        return llm.with_structured_output(LLMDecision)

    def _get_runner(self, model_name: str) -> Any:
        if model_name not in self._runners:
            self._runners[model_name] = self._runner_factory(model_name)
        return self._runners[model_name]

    def _ordered_models(self) -> list[str]:
        now = time.monotonic()
        ready = [m for m in self._models if self._cooldown_until.get(m, 0.0) <= now]
        cooling = [m for m in self._models if self._cooldown_until.get(m, 0.0) > now]
        return ready + cooling

    async def generate_decision(
        self,
        request: SupportReplyRequest,
        rag_context: str = "",
    ) -> tuple[LLMDecision, str]:
        messages = build_langchain_messages(request, rag_context=rag_context)
        last_error: Exception | None = None

        for model_name in self._ordered_models():
            runner = self._get_runner(model_name)
            try:
                result = await asyncio.wait_for(
                    runner.ainvoke(messages),
                    timeout=self._timeout,
                )
                if isinstance(result, LLMDecision):
                    decision = result
                else:
                    decision = LLMDecision.model_validate(result)
                return decision, model_name
            except Exception as exc:
                last_error = exc
                self._cooldown_until[model_name] = time.monotonic() + self._cooldown_seconds
                logger.warning(
                    "Model %s failed (%s: %s), cooling down for %.0fs and trying next fallback",
                    model_name,
                    type(exc).__name__,
                    exc,
                    self._cooldown_seconds,
                )

        assert last_error is not None
        raise last_error
