import json
from pathlib import Path
from typing import Any

import pytest

from app.agent.graph import SupportAgent
from app.agent.planner import plan_tool_calls
from app.config import Settings
from app.rag.chunker import load_and_chunk_directory
from app.rag.retriever import HybridRetriever
from app.schemas import ChatMessage, LLMDecision, SupportReplyRequest

ROOT = Path(__file__).resolve().parent.parent
DATASET: list[dict[str, Any]] = json.loads(
    (Path(__file__).resolve().parent / "eval_dataset.json").read_text(encoding="utf-8")
)


class _DummyLLM:
    async def generate_decision(
        self,
        request: SupportReplyRequest,
        rag_context: str = "",
    ) -> tuple[LLMDecision, str]:
        return LLMDecision(action="reply", reply="ok", confidence=0.95), "dummy"


@pytest.fixture(scope="module")
def retriever() -> HybridRetriever:
    chunks = load_and_chunk_directory(ROOT / "knowledge")
    return HybridRetriever(chunks=chunks, embedding_client=None)


@pytest.mark.parametrize("case", DATASET, ids=[c["id"] for c in DATASET])
def test_eval_retrieval_and_tool_planning(
    case: dict[str, Any],
    retriever: HybridRetriever,
) -> None:
    query = case["query"]

    # 1. Проверяем точность планировщика MCP-инструментов
    planned_ids = [c.tool_id for c in plan_tool_calls(query, max_tool_calls=3)]
    for expected_tool in case["expected_tools"]:
        assert expected_tool in planned_ids, (
            f"[{case['id']}] expected tool {expected_tool!r}, got {planned_ids}"
        )
    if not case["expected_tools"]:
        assert planned_ids == [], f"[{case['id']}] expected no tools, got {planned_ids}"

    # 2. Проверяем Recall@4 RAG-ретривера (нужный файл и ключевые факты в топ-4)
    if case["expected_sources"]:
        hits = retriever.search(query, top_k=4)
        hit_sources = {h.chunk.source for h in hits}
        combined_text = "\n".join(h.chunk.content for h in hits).lower()

        assert any(src in hit_sources for src in case["expected_sources"]), (
            f"[{case['id']}] expected one of {case['expected_sources']} in {hit_sources}"
        )
        for kw in case["expected_keywords"]:
            assert kw.lower() in combined_text, (
                f"[{case['id']}] keyword {kw!r} missing from retrieved chunks"
            )


@pytest.mark.parametrize(
    "case",
    [c for c in DATASET if c.get("expect_immediate_escalate")],
    ids=[c["id"] for c in DATASET if c.get("expect_immediate_escalate")],
)
async def test_eval_immediate_guardrail_escalation(case: dict[str, Any]) -> None:
    agent = SupportAgent(settings=Settings(), client=_DummyLLM())
    req = SupportReplyRequest(
        thread_key=f"eval:{case['id']}",
        messages=[ChatMessage(role="user", content=case["query"])],
    )
    res = await agent.reply(req)
    assert res.action == "escalate"
    assert res.escalation_reason == case["expect_immediate_escalate"]
