from pathlib import Path

from app.config import Settings
from app.llm.client import GigaChatSupportClient
from app.llm.prompts import ESCALATION_FALLBACK_REPLY
from app.llm.service import SupportService
from app.rag.chunker import load_and_chunk_directory
from app.rag.retriever import HybridRetriever
from app.schemas import ChatMessage, LLMDecision, SupportReplyRequest

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge"


class FakeLLMClient:
    def __init__(
        self,
        decision: LLMDecision | None = None,
        error: Exception | None = None,
        model_name: str = "GigaChat-3-Ultra",
    ) -> None:
        self._decision = decision
        self._error = error
        self._model_name = model_name
        self.called = False
        self.last_rag_context = ""

    async def generate_decision(
        self,
        request: SupportReplyRequest,
        rag_context: str = "",
    ) -> tuple[LLMDecision, str]:
        self.called = True
        self.last_rag_context = rag_context
        if self._error is not None:
            raise self._error
        assert self._decision is not None
        return self._decision, self._model_name


def _make_request(text: str = "Как подключить Telegram-уведомления?") -> SupportReplyRequest:
    return SupportReplyRequest(
        thread_key="u:101",
        user_plan="pro",
        user_name="Даниил",
        messages=[ChatMessage(role="user", content=text)],
    )


async def test_high_confidence_reply_passes_through_with_rag_sources() -> None:
    chunks = load_and_chunk_directory(KNOWLEDGE_DIR)
    retriever = HybridRetriever(chunks=chunks, embedding_client=None)
    client = FakeLLMClient(
        decision=LLMDecision(
            action="reply",
            reply="Тариф Pro стоит 290 ₽/мес и включает до 30 мониторов.",
            confidence=0.95,
        )
    )
    service = SupportService(
        settings=Settings(min_confidence=0.65),
        client=client,
        retriever=retriever,
    )

    res = await service.reply(_make_request("Сколько стоит тариф Pro?"))

    assert res.action == "reply"
    assert res.degraded is False
    assert res.model == "GigaChat-3-Ultra"
    assert any("pricing.md" in src for src in res.sources)
    assert "290" in client.last_rag_context


async def test_low_confidence_reply_is_forced_to_escalate() -> None:
    client = FakeLLMClient(
        decision=LLMDecision(
            action="reply",
            reply="Наверное, тариф стоит 999 рублей.",
            confidence=0.42,
        )
    )
    service = SupportService(settings=Settings(min_confidence=0.65), client=client)

    res = await service.reply(_make_request("Сколько стоит корпоративный тариф?"))

    assert res.action == "escalate"
    assert res.escalation_reason == "low_confidence"
    assert res.reply == ESCALATION_FALLBACK_REPLY
    assert res.escalation_summary is not None
    assert "0.42" in res.escalation_summary


async def test_multi_turn_conversation_escalates_without_calling_llm() -> None:
    client = FakeLLMClient(
        decision=LLMDecision(action="reply", reply="Попробуйте ещё раз", confidence=0.9)
    )
    service = SupportService(settings=Settings(max_ai_turns=3), client=client)
    req = SupportReplyRequest(
        thread_key="u:101",
        messages=[
            ChatMessage(role="user", content="Не работает SSL"),
            ChatMessage(role="assistant", content="Проверьте fullchain.pem"),
            ChatMessage(role="user", content="Проверил, не помогло"),
            ChatMessage(role="assistant", content="Перезапустите Nginx"),
            ChatMessage(role="user", content="Перезапустил, всё равно ошибка"),
            ChatMessage(role="assistant", content="Проверьте порт 443"),
            ChatMessage(role="user", content="Всё равно не работает!"),
        ],
    )

    res = await service.reply(req)

    assert res.action == "escalate"
    assert res.escalation_reason == "max_ai_turns"
    assert client.called is False


async def test_explicit_escalation_preserves_reason_and_summary() -> None:
    client = FakeLLMClient(
        decision=LLMDecision(
            action="escalate",
            reply=ESCALATION_FALLBACK_REPLY,
            confidence=0.95,
            escalation_reason="refund",
            escalation_summary="Пользователь просит возврат средств за тариф Pro.",
        )
    )
    service = SupportService(settings=Settings(min_confidence=0.65), client=client)

    res = await service.reply(_make_request("Хочу оформить возврат денег"))

    assert res.action == "escalate"
    assert res.escalation_reason == "refund"
    assert "возврат" in (res.escalation_summary or "")


async def test_llm_timeout_degrades_gracefully_to_skip() -> None:
    client = FakeLLMClient(error=TimeoutError("GigaChat timed out"))
    service = SupportService(settings=Settings(), client=client)

    res = await service.reply(_make_request())

    assert res.action == "skip"
    assert res.degraded is True
    assert res.escalation_reason == "llm_error"


async def test_model_fallback_chain_switches_on_quota_error() -> None:
    calls: list[str] = []

    class FakeRunner:
        def __init__(self, model_name: str) -> None:
            self._model_name = model_name

        async def ainvoke(self, _messages: list[object]) -> LLMDecision:
            calls.append(self._model_name)
            if self._model_name == "GigaChat-3-Ultra":
                raise RuntimeError("429 Too Many Requests: daily quota exceeded")
            return LLMDecision(
                action="reply",
                reply="Ответ от резервной модели",
                confidence=0.9,
            )

    settings = Settings(
        gigachat_credentials="dummy",
        gigachat_models="GigaChat-3-Ultra,GigaChat-2-Max,GigaChat-2",
        model_cooldown_seconds=900,
    )
    client = GigaChatSupportClient(settings=settings, runner_factory=FakeRunner)

    decision1, model1 = await client.generate_decision(_make_request())
    assert model1 == "GigaChat-2-Max"
    assert decision1.reply == "Ответ от резервной модели"

    # На втором запросе GigaChat-3-Ultra в cooldown, поэтому идём сразу в GigaChat-2-Max!
    _, model2 = await client.generate_decision(_make_request())
    assert model2 == "GigaChat-2-Max"
    assert calls == ["GigaChat-3-Ultra", "GigaChat-2-Max", "GigaChat-2-Max"]
