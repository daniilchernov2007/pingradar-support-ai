import httpx

from app import mcp_server
from app.tools.pingradar_client import PingRadarToolsClient


def _mock_transport(handler):
    return httpx.MockTransport(handler)


async def test_pingradar_client_compacts_checker_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/tools/mail_dns/check"
        return httpx.Response(
            200,
            json={
                "checker_id": "mail_dns",
                "target": "example.com",
                "status": "warn",
                "summary": "Отсутствует DMARC-запись",
                "duration_ms": 145,
                "location": "ru-msk-1",
                "issues": [
                    {
                        "severity": "warn",
                        "code": "DMARC_MISSING",
                        "title": "Нет DMARC-записи",
                        "detail": "TXT _dmarc.example.com не найден",
                        "fix_hint": "Добавьте v=DMARC1; p=none;",
                        "fix_snippet": "huge snippet omitted in compact view",
                    }
                ],
                "payload": {"raw_records": ["very", "large", "payload"]},
            },
        )

    client = PingRadarToolsClient("http://backend:8080", transport=_mock_transport(handler))
    res = await client.run_check("mail_dns", "example.com")

    assert res["status"] == "warn"
    assert res["checker_id"] == "mail_dns"
    assert len(res["issues"]) == 1
    assert res["issues"][0]["code"] == "DMARC_MISSING"
    assert "payload" not in res


async def test_pingradar_client_rejects_unknown_tool() -> None:
    client = PingRadarToolsClient("http://backend:8080")
    res = await client.run_check("rm_rf", "example.com")
    assert res["error"] == "INVALID_TOOL"


async def test_pingradar_client_handles_backend_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={
                "error": {
                    "code": "PRIVATE_ADDRESS_BLOCKED",
                    "message": "Проверка локальных IP запрещена.",
                }
            },
        )

    client = PingRadarToolsClient("http://backend:8080", transport=_mock_transport(handler))
    res = await client.run_check("http_uptime", "http://127.0.0.1")

    assert res["error"] == "PRIVATE_ADDRESS_BLOCKED"
    assert "локальных" in res["message"]


async def test_mcp_server_tool_executes_via_client() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/tools/ssl_domain/check"
        return httpx.Response(
            200,
            json={
                "checker_id": "ssl_domain",
                "target": "pingradar.ru",
                "status": "ok",
                "summary": "SSL валиден ещё 75 дней",
                "duration_ms": 80,
                "location": "ru-msk-1",
                "issues": [],
            },
        )

    client = PingRadarToolsClient("http://backend:8080", transport=_mock_transport(handler))
    mcp_server.set_tools_client(client)
    try:
        res = await mcp_server.check_ssl_domain("pingradar.ru")
        assert res["status"] == "ok"
        assert "75 дней" in res["summary"]
    finally:
        mcp_server.set_tools_client(None)
