from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app


def test_healthz_reports_unconfigured_llm() -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(gigachat_credentials="")
    try:
        client = TestClient(app)
        resp = client.get("/healthz")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok", "llm_configured": False}
    finally:
        app.dependency_overrides.clear()


def test_support_reply_skips_gracefully_without_credentials() -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(gigachat_credentials="")
    try:
        client = TestClient(app)
        resp = client.post(
            "/internal/support/reply",
            json={
                "thread_key": "u:42",
                "user_plan": "pro",
                "messages": [{"role": "user", "content": "Сколько стоит тариф Pro?"}],
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["action"] == "skip"
        assert data["degraded"] is True
    finally:
        app.dependency_overrides.clear()


def test_support_reply_rejects_empty_messages() -> None:
    client = TestClient(app)
    resp = client.post(
        "/internal/support/reply",
        json={"thread_key": "u:42", "messages": []},
    )
    assert resp.status_code == 422


def test_support_reply_checks_internal_token_when_configured() -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(internal_api_token="secret-123")
    try:
        client = TestClient(app)
        payload = {
            "thread_key": "u:42",
            "messages": [{"role": "user", "content": "Привет"}],
        }
        unauthorized = client.post("/internal/support/reply", json=payload)
        assert unauthorized.status_code == 401

        authorized = client.post(
            "/internal/support/reply",
            json=payload,
            headers={"X-Internal-Token": "secret-123"},
        )
        assert authorized.status_code == 200
    finally:
        app.dependency_overrides.clear()
