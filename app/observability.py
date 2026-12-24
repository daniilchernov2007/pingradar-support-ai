import base64
import json
import logging
import os
import time
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)


class LangfuseTracer:
    """Лёгкий OTLP-клиент трейсинга для Langfuse Cloud (v4 /api/public/otel/v1/traces).

    Работает напрямую поверх httpx без тяжёлых SDK. Если ключи не заданы — no-op.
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

        end_ns = time.time_ns()
        start_ns = max(0, end_ns - max(1, latency_ms) * 1_000_000)

        input_json = json.dumps({"message": user_input}, ensure_ascii=False)
        output_json = json.dumps(output, ensure_ascii=False)
        tags = [f"action:{output.get('action', 'unknown')}"]
        if output.get("model"):
            tags.append(f"model:{output['model']}")

        attrs: list[dict[str, Any]] = [
            {"key": "langfuse.session.id", "value": {"stringValue": thread_key}},
            {"key": "langfuse.trace.name", "value": {"stringValue": "pingradar-support-reply"}},
            {"key": "langfuse.trace.input", "value": {"stringValue": input_json}},
            {"key": "langfuse.trace.output", "value": {"stringValue": output_json}},
            {"key": "langfuse.observation.input", "value": {"stringValue": input_json}},
            {"key": "langfuse.observation.output", "value": {"stringValue": output_json}},
            {
                "key": "langfuse.trace.tags",
                "value": {"arrayValue": {"values": [{"stringValue": t} for t in tags]}},
            },
        ]
        for key, val in (metadata or {}).items():
            attrs.append(
                {
                    "key": f"langfuse.trace.metadata.{key}",
                    "value": {"stringValue": str(val)},
                }
            )

        payload = {
            "resourceSpans": [
                {
                    "resource": {
                        "attributes": [
                            {
                                "key": "service.name",
                                "value": {"stringValue": "pingradar-support-ai"},
                            }
                        ]
                    },
                    "scopeSpans": [
                        {
                            "scope": {"name": "pingradar-support-ai"},
                            "spans": [
                                {
                                    "traceId": os.urandom(16).hex(),
                                    "spanId": os.urandom(8).hex(),
                                    "name": "pingradar-support-reply",
                                    "kind": 1,
                                    "startTimeUnixNano": str(start_ns),
                                    "endTimeUnixNano": str(end_ns),
                                    "attributes": attrs,
                                }
                            ],
                        }
                    ],
                }
            ]
        }

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(
                    f"{self._host}/api/public/otel/v1/traces",
                    headers={"Authorization": self._auth_header},
                    json=payload,
                )
                if resp.status_code >= 400:
                    logger.warning(
                        "Langfuse OTLP HTTP %s: %s",
                        resp.status_code,
                        resp.text[:150],
                    )
        except Exception as exc:
            logger.warning("Langfuse trace failed (non-fatal): %s", exc)
