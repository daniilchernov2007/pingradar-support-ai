import base64
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class LangfuseTracer:
    """Лёгкий клиент трейсинга для Langfuse Cloud через REST API (без тяжёлых SDK).

    Если ключи LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY не заданы — работает как no-op.
    """

    def __init__(self, settings: Settings) -> None:
        self._enabled = settings.is_langfuse_configured
        self._host = settings.langfuse_host.rstrip("/")
        self._auth_header = ""
        if self._enabled:
            pub = settings.langfuse_public_key.get_secret_value().strip()
            sec = settings.langfuse_secret_key.get_secret_value().strip()
            token = base64.b64encode(f"{pub}:{sec}".encode()).decode("ascii")
            self._auth_header = f"Basic {token}"

    @property
    def enabled(self) -> bool:
        return self._enabled

    async def log_trace(
        self,
        *,
        thread_key: str,
        user_input: str,
        output: dict[str, Any],
        latency_ms: int,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if not self._enabled:
            return

        now_iso = datetime.now(UTC).isoformat()
        trace_id = str(uuid.uuid4())
        payload = {
            "batch": [
                {
                    "id": str(uuid.uuid4()),
                    "type": "trace-create",
                    "timestamp": now_iso,
                    "body": {
                        "id": trace_id,
                        "name": "pingradar-support-reply",
                        "sessionId": thread_key,
                        "input": {"message": user_input},
                        "output": output,
                        "metadata": {
                            "latency_ms": latency_ms,
                            **(metadata or {}),
                        },
                        "tags": [
                            f"action:{output.get('action', 'unknown')}",
                            *(
                                [f"model:{output['model']}"]
                                if output.get("model")
                                else []
                            ),
                        ],
                    },
                }
            ]
        }

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(
                    f"{self._host}/api/public/ingestion",
                    headers={"Authorization": self._auth_header},
                    json=payload,
                )
                if resp.status_code >= 400:
                    logger.warning(
                        "Langfuse ingestion HTTP %s: %s",
                        resp.status_code,
                        resp.text[:150],
                    )
        except Exception as exc:
            logger.warning("Langfuse trace failed (non-fatal): %s", exc)
