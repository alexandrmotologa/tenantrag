"""Safe document parsing, validation, and section-aware chunking."""

from __future__ import annotations

import json
import re

from tenantrag.models import SourceFormat

MAX_UPLOAD_BYTES = 4 * 1024 * 1024
MAX_UPLOAD_CHARS = 20_000
ALLOWED_EXTENSIONS: frozenset[str] = frozenset({".md", ".txt", ".json"})

_HEADING_RE = re.compile(r"^#{1,3}\s+(.+)$")


class DocumentValidationError(ValueError):
    """Raised when an uploaded policy document violates format or size limits."""


def parse_document_bytes(filename: str, raw_bytes: bytes) -> tuple[str, SourceFormat]:
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise DocumentValidationError("File exceeds the 4 MB upload limit.")
    if b"\x00" in raw_bytes:
        raise DocumentValidationError("Binary or null-byte payloads are rejected.")
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentValidationError("Only .md, .txt, and .json documents are supported.")
    try:
        decoded = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DocumentValidationError("Document must be valid UTF-8 text.") from exc
    fmt: SourceFormat = ext.lstrip(".")  # type: ignore[assignment]
    return normalize_document_text(decoded, fmt), fmt


def normalize_document_text(text: str, source_format: SourceFormat) -> str:
    if "\x00" in text:
        raise DocumentValidationError("Null bytes are not permitted in document text.")
    stripped = text.strip()
    if len(stripped) < 20:
        raise DocumentValidationError("Document content must be at least 20 characters.")
    if len(stripped) > MAX_UPLOAD_CHARS:
        raise DocumentValidationError(f"Document content exceeds {MAX_UPLOAD_CHARS} character limit.")

    if source_format == "json":
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise DocumentValidationError(f"Invalid JSON document: {exc.msg}") from exc
        if isinstance(parsed, dict):
            lines = [f"## {k}\n{json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v}" for k, v in parsed.items()]
            normalized = "\n\n".join(lines)
        elif isinstance(parsed, list):
            normalized = "\n\n".join(
                json.dumps(item, ensure_ascii=False) if isinstance(item, (dict, list)) else str(item)
                for item in parsed
            )
        else:
            normalized = str(parsed)
        return normalized[:MAX_UPLOAD_CHARS]
    return stripped


def chunk_document(
    text: str,
    max_chunk_chars: int = 700,
    overlap_chars: int = 100,
) -> list[tuple[str, str]]:
    """Split markdown/text into (section_title, chunk_content) tuples."""
    lines = text.splitlines()
    sections: list[tuple[str, list[str]]] = []
    current_title = "Overview"
    current_lines: list[str] = []

    for line in lines:
        match = _HEADING_RE.match(line.strip())
        if match:
            if current_lines and "\n".join(current_lines).strip():
                sections.append((current_title, current_lines))
            current_title = match.group(1).strip()[:100]
            current_lines = []
        else:
            current_lines.append(line)
    if current_lines and "\n".join(current_lines).strip():
        sections.append((current_title, current_lines))

    if not sections:
        sections = [("Overview", [text])]

    chunks: list[tuple[str, str]] = []
    for title, body_lines in sections:
        body = re.sub(r"\n{3,}", "\n\n", "\n".join(body_lines).strip())
        if len(body) <= max_chunk_chars:
            chunks.append((title, body))
            continue

        start = 0
        part = 1
        while start < len(body):
            end = min(start + max_chunk_chars, len(body))
            if end < len(body):
                split_at = body.rfind(". ", start + max_chunk_chars // 2, end)
                if split_at == -1:
                    split_at = body.rfind(" ", start + max_chunk_chars // 2, end)
                if split_at != -1:
                    end = split_at + 1
            slice_text = body[start:end].strip()
            if slice_text:
                label = title if part == 1 else f"{title} (Part {part})"
                chunks.append((label, slice_text))
                part += 1
            if end >= len(body):
                break
            start = max(end - overlap_chars, start + 1)

    return chunks
