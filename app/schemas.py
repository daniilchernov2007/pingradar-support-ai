from typing import Literal

from pydantic import BaseModel, Field

SupportAction = Literal["reply", "escalate", "skip"]


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class SupportReplyRequest(BaseModel):
    thread_key: str = Field(min_length=1, max_length=128)
    user_plan: str = Field(default="free", max_length=64)
    user_name: str | None = Field(default=None, max_length=128)
    messages: list[ChatMessage] = Field(min_length=1, max_length=50)


class LLMDecision(BaseModel):
    """Контракт Structured Output, который должна вернуть LLM."""

    action: Literal["reply", "escalate"] = Field(
        description="reply — ответить пользователю; escalate — передать диалог живому оператору"
    )
    reply: str = Field(
        min_length=1,
        max_length=2000,
        description=(
            "Ответ пользователю на русском (или нейтральное сообщение о передаче оператору)"
        ),
    )
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Уверенность модели в ответе от 0.0 до 1.0",
    )
    escalation_reason: str | None = Field(
        default=None,
        description=(
            "Код причины эскалации: refund | billing | low_confidence | human_requested"
        ),
    )
    escalation_summary: str | None = Field(
        default=None,
        description="Краткая выжимка проблемы для админа в Telegram (1-2 предложения)",
    )


class SupportReplyResponse(BaseModel):
    action: SupportAction
    reply: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    escalation_reason: str | None = None
    escalation_summary: str | None = None
    model: str | None = None
    sources: list[str] = Field(default_factory=list)
    tools_used: list[str] = Field(default_factory=list)
    degraded: bool = False
