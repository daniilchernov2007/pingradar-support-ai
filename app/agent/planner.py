import re
from dataclasses import dataclass

URL_OR_DOMAIN_RE = re.compile(
    r"(?:https?://)?(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,12}(?::\d{1,5})?(?:/[^\s,)\"']*)?",
    re.IGNORECASE,
)

HOST_PORT_RE = re.compile(r"\b(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,12}:\d{1,5}\b")

HUMAN_REQUEST_PATTERNS: tuple[str, ...] = (
    "позови человека",
    "позови оператора",
    "живого оператора",
    "живой оператор",
    "свяжи с человеком",
    "свяжи с оператором",
    "переключи на оператора",
    "talk to a human",
)

TOOL_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("mail_dns", ("spf", "dkim", "dmarc", "mx", "почт", "спам", "письм", "mail")),
    ("ssl_domain", ("ssl", "tls", "сертификат", "замочек", "https", "домен истека")),
    ("seo_guard", ("seo", "noindex", "robots", "индексац", "canonical", "редирект")),
    ("dns_lookup", ("dns", "ns ", "cname", "a-запис", "пропагац", "записи домена")),
    ("security_headers", ("заголовк", "hsts", "csp", "security header", "x-frame")),
    ("telegram_webhook", ("webhook", "вебхук", "телеграм-бот", "telegram bot")),
    ("yml_validator", ("yml", "xml", "фид", "feed", "маркет", "директ")),
    ("port_check", ("порт", "port", "3306", "5432", "6379", "22")),
    ("http_uptime", ("502", "504", "500", "503", "не открыва", "упал", "доступн", "ttfb", "http")),
]

DIAGNOSTIC_INTENT_WORDS: tuple[str, ...] = (
    "проверь",
    "проверить",
    "диагностик",
    "ругается",
    "ошибк",
    "почему",
    "не работает",
    "не открывается",
    "упал",
    "статус",
    "check",
)


@dataclass(frozen=True, slots=True)
class PlannedToolCall:
    tool_id: str
    address: str


def is_explicit_human_request(text: str) -> bool:
    low = text.lower()
    return any(pat in low for pat in HUMAN_REQUEST_PATTERNS)


def extract_target_address(text: str) -> str | None:
    """Извлекает URL, host:port или домен из текста сообщения."""
    for match in URL_OR_DOMAIN_RE.finditer(text):
        candidate = match.group(0).rstrip(".,;:!?")
        # Пропускаем email-адреса вида user@domain.ru
        start = match.start()
        if start > 0 and text[start - 1] == "@":
            continue
        return candidate
    return None


def plan_tool_calls(text: str, max_tool_calls: int = 3) -> list[PlannedToolCall]:
    """Определяет, какие чекеры PINGRADAR нужно запустить для диагностики (до max_tool_calls)."""
    target = extract_target_address(text)
    if not target:
        return []

    low = text.lower()
    # Если пользователь просто упомянул pingradar.ru без просьбы проверить сайт — не запускаем чекер
    if "pingradar.ru" in target.lower() and not any(w in low for w in DIAGNOSTIC_INTENT_WORDS):
        return []

    selected: list[str] = []
    if HOST_PORT_RE.search(target):
        selected.append("port_check")

    for tool_id, keywords in TOOL_KEYWORDS:
        if tool_id in selected:
            continue
        if any(kw in low for kw in keywords):
            selected.append(tool_id)
        if len(selected) >= max_tool_calls:
            break

    # Если домен указан с диагностическим вопросом, но конкретный тип не назван —
    # запускаем базовую пару http_uptime + ssl_domain.
    if not selected and any(w in low for w in DIAGNOSTIC_INTENT_WORDS):
        selected = ["http_uptime", "ssl_domain"]

    return [PlannedToolCall(tool_id=tid, address=target) for tid in selected[:max_tool_calls]]
