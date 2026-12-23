# PINGRADAR Support AI

AI-микросервис техподдержки для [PINGRADAR](https://pingradar.ru) на стеке **Python 3.12 + FastAPI + Pydantic v2 + GigaChat + Hybrid RAG + MCP + LangGraph**.

Рассчитан на работу в продакшене на VPS с 1 GB RAM (~90 МБ памяти на контейнер) с независимым деплоем через GHCR.

## Архитектура

```text
POST /internal/support/reply (от Go-бэкенда PINGRADAR)
        │
        ▼
[LangGraph StateGraph]
  1. guardrail          ──► 3+ ответа AI / запрос оператора ──► escalate (0 токенов)
  2. retrieve_and_plan  ──► Hybrid RAG (BM25 + Embeddings/char n-gram + RRF)
                            + выбор до 3 диагностических чекеров по домену/URL
  3. run_tools          ──► параллельный вызов чекеров PINGRADAR (asyncio.gather)
  4. generate_answer    ──► GigaChat Fallback Chain (Structured Output LLMDecision)
                            + порог min_confidence + трейсинг в Langfuse Cloud
```

## Ключевые фичи
- **Structured Output (`LLMDecision`)** — типизированный контракт `action: reply | escalate`, `confidence`, `escalation_reason`, `escalation_summary`.
- **GigaChat Model Fallback Chain** — автоматическое переключение моделей (`GigaChat-3-Ultra → GigaChat-2-Max → GigaChat-2-Pro → GigaChat-2`) с cooldown при 429 / исчерпании дневного лимита.
- **Hybrid RAG** — Markdown-база знаний (`knowledge/*.md`), чанкинг по заголовкам, `BM25 + Embeddings` (с бесплатным локальным `char n-gram` fallback) через `RRF`.
- **MCP-сервер (`app/mcp_server.py`)** — 9 диагностических чекеров `PINGRADAR` по стандарту Model Context Protocol (можно подключать к Claude Code / Cursor).
- **Human-in-the-loop & Graceful Degradation** — при сбое LLM или отсутствии ключа возвращает `action="skip", degraded=True`, не ломая основной чат.
- **Evals & CI/CD** — 16 эталонных тикетов в `tests/eval_dataset.json`, сборка в GHCR и независимый rolling-update `ai-service` на VPS.

## Быстрый старт

```bash
cp .env.example .env
# Укажите GIGACHAT_CREDENTIALS в .env

uv sync
uv run ruff check .
uv run pytest -v
uv run uvicorn app.main:app --port 8090
```

## Запуск MCP-сервера (для Claude Code / Cursor)

```bash
uv run python -m app.mcp_server
```
