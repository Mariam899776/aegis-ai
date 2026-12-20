"""Plain text parsing.

Pages are estimated from length, marked as such, and paragraphs are kept intact.
"""

from __future__ import annotations

from app.services.ingestion.parsers.base import EmptyDocumentError, ParsedDocument, ParsedPage

CHARS_PER_PAGE = 3200


def parse(data: bytes) -> ParsedDocument:
    for encoding in ("utf-8-sig", "cp1256", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover
        raise EmptyDocumentError()

    if not text.strip():
        raise EmptyDocumentError()

    paragraphs = [
        block.strip() for block in text.replace("\r\n", "\n").split("\n\n") if block.strip()
    ]
    if not paragraphs:
        paragraphs = [line.strip() for line in text.splitlines() if line.strip()]

    pages: list[ParsedPage] = []
    buffer: list[str] = []
    size = 0
    number = 1
    for paragraph in paragraphs:
        if size + len(paragraph) > CHARS_PER_PAGE and buffer:
            pages.append(
                ParsedPage(number=number, text="\n\n".join(buffer), label=f"Page {number}")
            )
            number += 1
            buffer, size = [], 0
        buffer.append(paragraph)
        size += len(paragraph)
    if buffer:
        pages.append(ParsedPage(number=number, text="\n\n".join(buffer), label=f"Page {number}"))

    return ParsedDocument(
        pages=pages, title=None, page_mode="estimated", metadata={"encoding": encoding}
    )
