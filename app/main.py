from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, status

from app.agent.graph import SupportAgent
from app.config import Settings, get_settings
from app.llm.client import GigaChatSupportClient
from app.observability import LangfuseTracer
from app.rag.chunker import load_and_chunk_directory
from app.rag.embeddings import GigaChatEmbeddingClient
from app.rag.retriever import HybridRetriever
from app.schemas import SupportReplyRequest, SupportReplyResponse
from app.tools.pingradar_client import PingRadarToolsClient

SettingsDep = Annotated[Settings, Depends(get_settings)]

app = FastAPI(
    title="PINGRADAR Support AI",
    version="1.0.0",
)


@lru_cache
def get_retriever() -> HybridRetriever:
    settings = get_settings()
    chunks = load_and_chunk_directory(Path(settings.knowledge_dir))
    embedder = GigaChatEmbeddingClient(settings) if settings.is_llm_configured else None
    return HybridRetriever(chunks=chunks, embedding_client=embedder)


@lru_cache
def get_llm_client() -> GigaChatSupportClient | None:
    settings = get_settings()
    if not settings.is_llm_configured:
        return None
    return GigaChatSupportClient(settings)


@lru_cache
def get_tools_client() -> PingRadarToolsClient:
    settings = get_settings()
    return PingRadarToolsClient(
        base_url=settings.pingradar_backend_url,
        timeout_seconds=settings.tool_timeout_seconds,
    )


@lru_cache
def get_tracer() -> LangfuseTracer:
    return LangfuseTracer(get_settings())


def get_support_agent(settings: SettingsDep) -> SupportAgent:
    client = get_llm_client() if settings.is_llm_configured else None
    return SupportAgent(
        settings=settings,
        client=client,
        retriever=get_retriever(),
        tools_client=get_tools_client(),
        tracer=get_tracer(),
    )


SupportAgentDep = Annotated[SupportAgent, Depends(get_support_agent)]


def verify_internal_token(
    settings: SettingsDep,
    x_internal_token: Annotated[str | None, Header()] = None,
) -> None:
    expected = settings.internal_api_token.get_secret_value().strip()
    if expected and x_internal_token != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid internal token",
        )


@app.get("/healthz")
async def healthz(settings: SettingsDep) -> dict[str, object]:
    return {
        "status": "ok",
        "llm_configured": settings.is_llm_configured,
    }


@app.post(
    "/internal/support/reply",
    response_model=SupportReplyResponse,
    dependencies=[Depends(verify_internal_token)],
)
async def support_reply(
    payload: SupportReplyRequest,
    agent: SupportAgentDep,
) -> SupportReplyResponse:
    return await agent.reply(payload)
