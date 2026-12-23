import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

ALLOWED_TOOLS: frozenset[str] = frozenset(
    {
        "http_uptime",
        "ssl_domain",
        "mail_dns",
        "seo_guard",
        "dns_lookup",
        "security_headers",
        "port_check",
        "telegram_webhook",
        "yml_validator",
    }
)


def compact_check_result(raw: dict[str, Any]) -> dict[str, Any]:
    """Сжимает ответ Go-чекера до ключевых полей, чтобы не тратить лишние токены LLM."""
    issues = []
    for item in raw.get("issues") or []:
        if not isinstance(item, dict):
            continue
        issues.append(
            {
                "severity": item.get("severity"),
                "code": item.get("code"),
                "title": item.get("title"),
                "detail": item.get("detail"),
                "fix_hint": item.get("fix_hint"),
            }
        )

    return {
        "checker_id": raw.get("checker_id"),
        "target": raw.get("target"),
        "status": raw.get("status"),
        "summary": raw.get("summary"),
        "duration_ms": raw.get("duration_ms"),
        "location": raw.get("location"),
        "issues": issues[:8],
    }


class PingRadarToolsClient:
    """Асинхронный клиент к публичным чекерам Go-бэкенда PINGRADAR."""

    def __init__(
        self,
        base_url: str,
        timeout_seconds: float = 12.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._transport = transport

    def _make_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            timeout=self._timeout,
            transport=self._transport,
        )

    async def list_tools(self) -> list[dict[str, Any]]:
        try:
            async with self._make_client() as client:
                resp = await client.get("/api/v1/tools")
                resp.raise_for_status()
                data = resp.json()
                tools = data.get("tools")
                return tools if isinstance(tools, list) else []
        except Exception as exc:
            logger.warning("Failed to list PINGRADAR tools: %s", exc)
            return []

    async def run_check(
        self,
        tool_id: str,
        address: str,
        params: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        if tool_id not in ALLOWED_TOOLS:
            return {
                "error": "INVALID_TOOL",
                "message": f"Неизвестный инструмент: {tool_id}",
            }

        clean_address = address.strip()
        if not clean_address:
            return {
                "error": "INVALID_ADDRESS",
                "message": "Укажите домен, URL или host:port для проверки.",
            }

        payload: dict[str, Any] = {"address": clean_address}
        if params:
            payload["params"] = params

        try:
            async with self._make_client() as client:
                resp = await client.post(f"/api/v1/tools/{tool_id}/check", json=payload)
                if resp.status_code >= 400:
                    err_body = resp.json() if resp.content else {}
                    err_info = err_body.get("error", {}) if isinstance(err_body, dict) else {}
                    return {
                        "error": err_info.get("code", f"HTTP_{resp.status_code}"),
                        "message": err_info.get("message", resp.text[:200]),
                    }
                return compact_check_result(resp.json())
        except Exception as exc:
            logger.warning("Tool check %s(%s) failed: %s", tool_id, clean_address, exc)
            return {
                "error": "TOOL_CALL_FAILED",
                "message": f"Не удалось выполнить проверку {tool_id}: {type(exc).__name__}",
            }
