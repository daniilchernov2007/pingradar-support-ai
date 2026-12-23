from pathlib import Path

import httpx

from app.agent.graph import SupportAgent
from app.config import Settings
from app.rag.chunker import load_and_chunk_directory
from app.rag.retriever import HybridRetriever
from app.schemas import ChatMessage, LLMDecision, SupportReplyRequest
from app.tools.pingradar_client import PingRadarToolsClient

KNOWLEDGE_DIR = Path(__file__).resolve().parent.parent / "knowledge"


class FakeLLMClient:
    def __init__(self, decision: LLMDecision) -> None:
        self._decision = decision
        self.called = False
        self.last_context = ""

    async def generate_decision(
        self,
        request: SupportReplyRequest,
        rag_context: str = "",
    ) -> tuple[LLMDecision, str]:
        self.called = True
        self.last_context = rag_context
        return self._decision, "GigaChat-3-Ultra"


def _make_tools_client(called_paths: list[str]) -> PingRadarToolsClient:
    def handler(request: httpx.Request) -> httpx.Response:
        called_paths.append(request.url.path)
        tool_id = request.url.path.split("/")[4]
        return httpx.Response(
            200,
            json={
                "checker_id": tool_id,
                "target": "example.com",
                "status": "warn",
                "summary": f"Найдена проблема в {tool_id}",
                "duration_ms": 50,
                "location": "ru-msk-1",
                "issues": [
                    {
                        "severity": "warn",
                        "code": "SAMPLE_ISSUE",
                        "title": "Тестовая проблема",
                        "detail": "Детали проблемы",
                        "fix_hint": "Добавьте нужную запись",
                    }
                ],
            },
        )

    return PingRadarToolsClient("http://backend:8080", transport=httpx.MockTransport(handler))


async def test_agent_runs_diagnostic_tools_and_passes_results_to_llm() -> None:
    called_paths: list[str] = []
    tools_client = _make_tools_client(called_paths)
    llm = FakeLLMClient(
        LLMDecision(
            action="reply",
            reply="Проверил example.com: нужно добавить DMARC и обновить SSL.",
            confidence=0.95,
        )
    )
    retriever = HybridRetriever(load_and_chunk_directory(KNOWLEDGE_DIR), embedding_client=None)
    agent = SupportAgent(
        settings=Settings(max_tool_calls=3),
        client=llm,
        retriever=retriever,
        tools_client=tools_client,
    )

    req = SupportReplyRequest(
        thread_key="u:1",
        messages=[ChatMessage(role="user", content="Почему на example.com ругается на SPF и SSL?")],
    )
    res = await agent.reply(req)

    assert res.action == "reply"
    assert set(res.tools_used) == {"mail_dns", "ssl_domain"}
    assert "/api/v1/tools/mail_dns/check" in called_paths
    assert "/api/v1/tools/ssl_domain/check" in called_paths
    assert "SAMPLE_ISSUE" in llm.last_context


async def test_agent_caps_tool_calls_at_max_tool_calls() -> None:
    called_paths: list[str] = []
    tools_client = _make_tools_client(called_paths)
    llm = FakeLLMClient(LLMDecision(action="reply", reply="Готово", confidence=0.9))
    agent = SupportAgent(
        settings=Settings(max_tool_calls=3),
        client=llm,
        tools_client=tools_client,
    )

    req = SupportReplyRequest(
        thread_key="u:2",
        messages=[
            ChatMessage(
                role="user",
                content="Проверь example.com на всё: ssl, spf, dns, seo, заголовки и http 502",
            )
        ],
    )
    res = await agent.reply(req)

    assert len(res.tools_used) == 3
    assert len(called_paths) == 3


async def test_agent_skips_tools_for_faq_question() -> None:
    called_paths: list[str] = []
    tools_client = _make_tools_client(called_paths)
    llm = FakeLLMClient(LLMDecision(action="reply", reply="Тариф Pro — 290 ₽/мес", confidence=0.95))
    retriever = HybridRetriever(load_and_chunk_directory(KNOWLEDGE_DIR), embedding_client=None)
    agent = SupportAgent(
        settings=Settings(),
        client=llm,
        retriever=retriever,
        tools_client=tools_client,
    )

    req = SupportReplyRequest(
        thread_key="u:3",
        messages=[ChatMessage(role="user", content="Сколько стоит тариф Pro?")],
    )
    res = await agent.reply(req)

    assert res.tools_used == []
    assert called_paths == []
    assert any("pricing.md" in s for s in res.sources)


async def test_agent_escalates_immediately_on_human_request() -> None:
    called_paths: list[str] = []
    tools_client = _make_tools_client(called_paths)
    llm = FakeLLMClient(LLMDecision(action="reply", reply="Нет", confidence=0.99))
    agent = SupportAgent(
        settings=Settings(),
        client=llm,
        tools_client=tools_client,
    )

    req = SupportReplyRequest(
        thread_key="u:4",
        messages=[ChatMessage(role="user", content="Позови живого оператора, пожалуйста")],
    )
    res = await agent.reply(req)

    assert res.action == "escalate"
    assert res.escalation_reason == "human_requested"
    assert llm.called is False
    assert called_paths == []
