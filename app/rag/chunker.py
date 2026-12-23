import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

HEADING_RE = re.compile(r"^(#{1,3})\s+(.+)$", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class Chunk:
    id: str
    source: str
    section: str
    content: str
    content_hash: str


def _split_long_text(text: str, max_chars: int, overlap: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]

    parts: list[str] = []
    start = 0
    step = max(1, max_chars - overlap)
    while start < len(text):
        end = min(len(text), start + max_chars)
        parts.append(text[start:end].strip())
        if end >= len(text):
            break
        start += step
    return [p for p in parts if p]


def chunk_markdown(
    text: str,
    source: str,
    max_chars: int = 800,
    overlap: int = 100,
) -> list[Chunk]:
    """Режет Markdown по заголовкам ##/### с fallback-нарезкой длинных секций."""
    lines = text.splitlines()
    doc_title = source
    current_section = "Общее"
    buffer: list[str] = []
    raw_sections: list[tuple[str, str]] = []

    def flush() -> None:
        body = "\n".join(buffer).strip()
        if body:
            raw_sections.append((current_section, body))
        buffer.clear()

    for line in lines:
        m = HEADING_RE.match(line.strip())
        if m:
            level, title = len(m.group(1)), m.group(2).strip()
            if level == 1:
                doc_title = title
                continue
            flush()
            current_section = title
        else:
            buffer.append(line)
    flush()

    chunks: list[Chunk] = []
    idx = 0
    for section, body in raw_sections:
        header_prefix = f"{doc_title} — {section}\n"
        for piece in _split_long_text(body, max_chars=max_chars, overlap=overlap):
            full_text = f"{header_prefix}{piece}".strip()
            digest = hashlib.sha256(full_text.encode("utf-8")).hexdigest()[:16]
            chunks.append(
                Chunk(
                    id=f"{source}#{idx}",
                    source=source,
                    section=section,
                    content=full_text,
                    content_hash=digest,
                )
            )
            idx += 1
    return chunks


def load_and_chunk_directory(
    knowledge_dir: Path,
    max_chars: int = 800,
    overlap: int = 100,
) -> list[Chunk]:
    if not knowledge_dir.exists():
        return []

    chunks: list[Chunk] = []
    for md_path in sorted(knowledge_dir.glob("*.md")):
        text = md_path.read_text(encoding="utf-8")
        chunks.extend(
            chunk_markdown(
                text=text,
                source=md_path.name,
                max_chars=max_chars,
                overlap=overlap,
            )
        )
    return chunks
