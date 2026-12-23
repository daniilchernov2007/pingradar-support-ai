import asyncio
import json
import logging
import time
from typing import Any, Literal, TypedDict

from langgraph.graph import END, StateGraph

from app.agent.planner import PlannedToolCall, is_explicit_human_request, plan_tool_calls
from app.config import Settings
from app.llm.client import SupportLLMClient
from app.llm.prompts import ESCALATION_FALLBACK_REPLY
from app.observability import LangfuseTracer
from app.rag.retriever import HybridRetriever
from app.schemas import SupportReplyRequest, SupportReplyResponse
from app.tools.pingradar_client import PingRadarToolsClient

logger = logging.getLogger(__name__)


class AgentState(TypedDict, total=False):
    request: SupportReplyRequest
    rag_context: str
    sources: list[str]
    planned_tools: list[PlannedToolCall]
    tool_outputs: list[dict[str, Any]]
    tools_used: list[str]
    response: SupportReplyResponse


class SupportAgent:
    """Агент техподдержки PINGRADAR на LangGraph (StateGraph):
    guardrail -> retrieve_and_plan -> [run_tools] -> generate_answer.
    """

    def __init__(
        self,
        settings: Settings,
        client: SupportLLMClient | None,
        retriever: HybridRetriever | None = None,
        tools_client: PingRadarToolsClient | None = None,
        tracer: LangfuseTracer | None = None,
    ) -> None:
        self._settings = settings
        self._client = client
        self._retriever = retriever
        self._tools_client = tools_client
        self._tracer = tracer
        self._graph = self._build_graph()

    def _build_graph(self) -> Any:
        builder = StateGraph(AgentState)
        builder.add_node("guardrail", self._guardrail_node)
        builder.add_node("retrieve_and_plan", self._retrieve_and_plan_node)
        builder.add_node("run_tools", self._run_tools_node)
        builder.add_node("generate_answer", self._generate_answer_node)

        builder.set_entry_point("guardrail")
        builder.add_conditional_edges(
            "guardrail",
            self._after_guardrail,
            {"done": END, "continue": "retrieve_and_plan"},
        )
        builder.add_conditional_edges(
            "retrieve_and_plan",
            self._after_plan,
            {"tools": "run_tools", "answer": "generate_answer"},
        )
        builder.add_edge("run_tools", "generate_answer")
        builder.add_edge("generate_answer", END)
        return builder.compile()

    def _guardrail_node(self, state: AgentState) -> dict[str, Any]:
        req = state["request"]
        last_msg = req.messages[-1].content

        # 1. Детерминированный multi-turn guardrail (0 мс, 0 токенов)
        assistant_turns = sum(1 for m in req.messages if m.role == "assistant")
        if assistant_turns >= self._settings.max_ai_turns:
            return {
                "response": SupportReplyResponse(
                    action="escalate",
                    reply=ESCALATION_FALLBACK_REPLY,
                    confidence=1.0,
                    escalation_reason="max_ai_turns",
                    escalation_summary=(
                        f"Диалог затянулся ({assistant_turns} ответов AI). "
                        f"Последнее сообщение: {last_msg[:120]}"
                    ),
                )
            }

        # 2. Явный запрос живого оператора — эскалируем мгновенно без LLM
        if is_explicit_human_request(last_msg):
            return {
                "response": SupportReplyResponse(
                    action="escalate",
                    reply=ESCALATION_FALLBACK_REPLY,
                    confidence=1.0,
                    escalation_reason="human_requested",
                    escalation_summary=f"Пользователь просит живого оператора: {last_msg[:120]}",
                )
            }

        # 3. Graceful degradation, если LLM не настроена
        if self._client is None:
            return {
                "response": SupportReplyResponse(
                    action="skip",
                    degraded=True,
                    escalation_reason="llm_not_configured",
                )
            }

        return {}

    def _after_guardrail(self, state: AgentState) -> Literal["done", "continue"]:
        return "done" if "response" in state else "continue"

    def _retrieve_and_plan_node(self, state: AgentState) -> dict[str, Any]:
        req = state["request"]
        user_messages = [m.content for m in req.messages if m.role == "user"]
        query = " ".join(user_messages[-2:]).strip()
        last_user_msg = user_messages[-1] if user_messages else ""

        # RAG поиск по базе знаний
        rag_context = ""
        sources: list[str] = []
        if self._retriever is not None and query:
            hits = self._retriever.search(query, top_k=self._settings.rag_top_k)
            blocks: list[str] = []
            for hit in hits:
                label = f"{hit.chunk.source} :: {hit.chunk.section}"
                sources.append(label)
                blocks.append(f"[{label}]\n{hit.chunk.content}")
            rag_context = "\n\n".join(blocks)

        # Планирование вызовов диагностических чекеров PINGRADAR
        planned: list[PlannedToolCall] = []
        if self._tools_client is not None and last_user_msg:
            planned = plan_tool_calls(
                last_user_msg,
                max_tool_calls=self._settings.max_tool_calls,
            )

        return {
            "rag_context": rag_context,
            "sources": sources,
            "planned_tools": planned,
            "tools_used": [],
        }

    def _after_plan(self, state: AgentState) -> Literal["tools", "answer"]:
        return "tools" if state.get("planned_tools") else "answer"

    async def _run_tools_node(self, state: AgentState) -> dict[str, Any]:
        planned = state.get("planned_tools") or []
        if not planned or self._tools_client is None:
            return {"tool_outputs": [], "tools_used": []}

        tasks = [
            self._tools_client.run_check(call.tool_id, call.address)
            for call in planned
        ]
        results = await asyncio.gather(*tasks)
        tools_used = [call.tool_id for call in planned]
        return {
            "tool_outputs": list(results),
            "tools_used": tools_used,
        }

    async def _generate_answer_node(self, state: AgentState) -> dict[str, Any]:
        req = state["request"]
        sources = state.get("sources") or []
        tools_used = state.get("tools_used") or []

        context_parts: list[str] = []
        if state.get("rag_context"):
            context_parts.append(state["rag_context"])

        tool_outputs = state.get("tool_outputs") or []
        if tool_outputs:
            tools_json = json.dumps(tool_outputs, ensure_ascii=False, indent=2)
            context_parts.append(
                "=== Результаты живой диагностики чекерами PINGRADAR ===\n"
                "Используй эти реальные данные проверки, чтобы объяснить причину и дать фикс:\n"
                f"{tools_json}"
            )

        combined_context = "\n\n".join(context_parts)

        assert self._client is not None
        try:
            decision, model_used = await self._client.generate_decision(
                req,
                rag_context=combined_context,
            )
        except Exception as exc:
            logger.warning(
                "All LLM models failed for thread %s: %s: %s",
                req.thread_key,
                type(exc).__name__,
                exc,
            )
            return {
                "response": SupportReplyResponse(
                    action="skip",
                    degraded=True,
                    sources=sources,
                    tools_used=tools_used,
                    escalation_reason="llm_error",
                )
            }

        if decision.action == "reply" and decision.confidence < self._settings.min_confidence:
            last_msg = req.messages[-1].content[:120]
            return {
                "response": SupportReplyResponse(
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
                    tools_used=tools_used,
                )
            }

        return {
            "response": SupportReplyResponse(
                action=decision.action,
                reply=decision.reply,
                confidence=decision.confidence,
                escalation_reason=decision.escalation_reason,
                escalation_summary=decision.escalation_summary,
                model=model_used,
                sources=sources,
                tools_used=tools_used,
            )
        }

    async def reply(self, request: SupportReplyRequest) -> SupportReplyResponse:
        started = time.perf_counter()
        final_state = await self._graph.ainvoke({"request": request})
        response: SupportReplyResponse = final_state["response"]
        latency_ms = int((time.perf_counter() - started) * 1000)

        if self._tracer is not None and self._tracer.enabled:
            await self._tracer.log_trace(
                thread_key=request.thread_key,
                user_input=request.messages[-1].content,
                output=response.model_dump(),
                latency_ms=latency_ms,
                metadata={
                    "user_plan": request.user_plan,
                    "messages_count": len(request.messages),
                },
            )
        return response
