"""MCP-сервер поверх диагностических чекеров PINGRADAR.

Запуск локально (stdio, совместим с Claude Code / Cursor):
    uv run python -m app.mcp_server
"""

from typing import Any

from mcp.server.mcpserver import MCPServer

from app.config import get_settings
from app.tools.pingradar_client import PingRadarToolsClient

mcp = MCPServer("pingradar-tools")

_client_override: PingRadarToolsClient | None = None


def set_tools_client(client: PingRadarToolsClient | None) -> None:
    """Позволяет подменить HTTP-клиент в тестах."""
    global _client_override
    _client_override = client


def _get_client() -> PingRadarToolsClient:
    if _client_override is not None:
        return _client_override
    settings = get_settings()
    return PingRadarToolsClient(
        base_url=settings.pingradar_backend_url,
        timeout_seconds=settings.tool_timeout_seconds,
    )


@mcp.tool()
async def list_pingradar_tools() -> list[dict[str, Any]]:
    """Вернуть список всех доступных диагностических утилит PINGRADAR."""
    return await _get_client().list_tools()


@mcp.tool()
async def check_http_uptime(url: str) -> dict[str, Any]:
    """Проверить доступность сайта из Москвы (код HTTP, TTFB, DNS/TLS)."""
    return await _get_client().run_check("http_uptime", url)


@mcp.tool()
async def check_ssl_domain(domain: str) -> dict[str, Any]:
    """Проверить SSL-сертификат, цепочку Intermediate CA, версию TLS и срок домена."""
    return await _get_client().run_check("ssl_domain", domain)


@mcp.tool()
async def check_mail_dns(domain: str) -> dict[str, Any]:
    """Проверить почтовые DNS-записи домена (SPF, DKIM, DMARC, MX) и проблемы доставляемости."""
    return await _get_client().run_check("mail_dns", domain)


@mcp.tool()
async def check_seo_guard(url: str) -> dict[str, Any]:
    """Проверить сайт на закрытие от индексации (robots.txt, noindex, X-Robots-Tag, редиректы)."""
    return await _get_client().run_check("seo_guard", url)


@mcp.tool()
async def check_dns_lookup(domain: str) -> dict[str, Any]:
    """Проверить DNS-записи (A, AAAA, CNAME, NS, MX, TXT) через Яндекс, Cloudflare и Google DNS."""
    return await _get_client().run_check("dns_lookup", domain)


@mcp.tool()
async def check_security_headers(url: str) -> dict[str, Any]:
    """Проверить заголовки безопасности HTTP (HSTS, CSP, X-Frame-Options) и оценку A+..F."""
    return await _get_client().run_check("security_headers", url)


@mcp.tool()
async def check_tcp_port(address: str) -> dict[str, Any]:
    """Проверить открытость TCP-порта в формате host:port (например example.com:443)."""
    return await _get_client().run_check("port_check", address)


@mcp.tool()
async def check_telegram_webhook(url: str) -> dict[str, Any]:
    """Продиагностировать HTTPS-эндпоинт Webhook Telegram-бота (порт, SSL-цепочка, POST-ответ)."""
    return await _get_client().run_check("telegram_webhook", url)


@mcp.tool()
async def check_yml_feed(url: str) -> dict[str, Any]:
    """Проверить YML/XML товарный фид для Яндекс.Маркета, Директа, Ozon или Авито."""
    return await _get_client().run_check("yml_validator", url)


if __name__ == "__main__":
    mcp.run()
