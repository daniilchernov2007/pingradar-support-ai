import logging

from app.config import Settings
from app.llm.client import SupportLLMClient
from app.llm.prompts import ESCALATION_FALLBACK_REPLY
from app.rag.retriever import HybridRetriever
from app.schemas import SupportReplyRequest, SupportReplyResponse

logger = logging.getLogger(__name__)


class SupportService:
    def __init__(
        self,
        settings: Settings,
        client: SupportLLMClient | None,
        retriever: HybridRetriever | None = None,
    ) -> None:
        self._settings = settings
        self._client = client
        self._retriever = retriever

    def _build_rag_context(self, request: SupportReplyRequest) -> tuple[str, list[str]]:
        if self._retriever is None:
            return "", []

        user_messages = [m.content for m in request.messages if m.role == "user"]
        query = " ".join(user_messages[-2:]).strip()
        if not query:
            return "", []

        hits = self._retriever.search(query, top_k=self._settings.rag_top_k)
        if not hits:
            return "", []

        blocks: list[str] = []
        sources: list[str] = []
        for hit in hits:
            label = f"{hit.chunk.source} :: {hit.chunk.section}"
            sources.append(label)
            blocks.append(f"[{label}]\n{hit.chunk.content}")
        return "\n\n".join(blocks), sources

    async def reply(self, request: SupportReplyRequest) -> SupportReplyResponse:
        # 1. Детерминированный multi-turn guardrail:
        # если бот уже отвечал N раз, а диалог продолжается — подключаем живого оператора.
        assistant_turns = sum(1 for m in request.messages if m.role == "assistant")
        if assistant_turns >= self._settings.max_ai_turns:
            last_msg = request.messages[-1].content[:120]
            return SupportReplyResponse(
                action="escalate",
                reply=ESCALATION_FALLBACK_REPLY,
                confidence=1.0,
                escalation_reason="max_ai_turns",
                escalation_summary=(
                    f"Диалог затянулся ({assistant_turns} ответов AI). "
                    f"Последнее сообщение: {last_msg}"
                ),
            )

        if self._client is None:
            return SupportReplyResponse(
                action="skip",
                degraded=True,
                escalation_reason="llm_not_configured",
            )

        # 2. Гибридный RAG-поиск по базе знаний PINGRADAR
        rag_context, sources = self._build_rag_context(request)

        # 3. Вызов GigaChat через Model Fallback Chain
        try:
            decision, model_used = await self._client.generate_decision(
                request,
                rag_context=rag_context,
            )
        except Exception as exc:
            logger.warning(
                "All LLM models failed for thread %s: %s: %s",
                request.thread_key,
                type(exc).__name__,
                exc,
            )
            return SupportReplyResponse(
                action="skip",
                degraded=True,
                sources=sources,
                escalation_reason="llm_error",
            )

        # 4. Детерминированный guardrail по порогу уверенности
        if decision.action == "reply" and decision.confidence < self._settings.min_confidence:
            last_msg = request.messages[-1].content[:120]
            return SupportReplyResponse(
                action="escalate",
                reply=ESCALATION_FALLBACK_REPLY,
                confidence=decision.confidence,
                escalation_reason="low_confidence",
                escalation_summary=(
                    decision.escalation_summary
                    or f"Низкая уверенность AI ({decision.confidence:.2f}): {last_msg}"
                ),
                model=model_used,
                sources=sources,
            )

        return SupportReplyResponse(
            action=decision.action,
            reply=decision.reply,
            confidence=decision.confidence,
            escalation_reason=decision.escalation_reason,
            escalation_summary=decision.escalation_summary,
            model=model_used,
            sources=sources,
        )
