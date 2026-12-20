"""DOCX parsing with python-docx.

Body content is read in document order so a table that sits between two
paragraphs stays in place instead of being appended at the end. Heading styles
build a section path, which is what a citation quotes as "section".

A DOCX has no fixed page numbers - they depend on the renderer - so pages are
estimated from length and the document is marked ``page_mode="estimated"``. The
API and the citation engine report that, so a page reference is never presented
as exact when it is not.
"""

from __future__ import annotations

import io
from collections.abc import Iterator
from typing import Any

from docx import Document as DocxDocument
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.services.ingestion.parsers.base import (
    EmptyDocumentError,
    ParsedDocument,
    ParsedPage,
    ParseError,
)

#: Roughly a printed page of body text; used only to group flow content.
CHARS_PER_PAGE = 3200


def _iter_block_items(document: Any) -> Iterator[Paragraph | Table]:
    """Yield paragraphs and tables in document order.

    python-docx ships no usable type for ``Document``, so the argument is ``Any``
    and the yielded types are narrowed here.
    """
    from docx.oxml.ns import qn

    body = document.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            yield Paragraph(child, document)
        elif child.tag == qn("w:tbl"):
            yield Table(child, document)


def _table_text(table: Table) -> str:
    rows = []
    for row in table.rows:
        cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
        if any(cells):
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def parse(data: bytes) -> ParsedDocument:
    try:
        document = DocxDocument(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001
        raise ParseError("The DOCX could not be opened.", code="docx_unreadable") from exc

    blocks: list[str] = []
    headings: list[str] = []
    title: str | None = None

    for item in _iter_block_items(document):
        if isinstance(item, Paragraph):
            text = item.text.strip()
            if not text:
                continue
            style = (item.style.name or "").lower() if item.style is not None else ""
            if style.startswith("heading") or style == "title":
                level = style.replace("heading", "").strip() or "1"
                try:
                    depth = max(1, int(level))
                except ValueError:
                    depth = 1
                headings = headings[: depth - 1] + [text]
                if title is None and (style == "title" or depth == 1):
                    title = text
                blocks.append(f"{'#' * depth} {text}")
            else:
                blocks.append(text)
        else:
            table_text = _table_text(item)
            if table_text:
                blocks.append(table_text)

    if not blocks:
        raise EmptyDocumentError()

    # Group blocks into estimated pages, keeping block boundaries intact.
    pages: list[ParsedPage] = []
    buffer: list[str] = []
    size = 0
    number = 1
    for block in blocks:
        if size + len(block) > CHARS_PER_PAGE and buffer:
            pages.append(
                ParsedPage(number=number, text="\n\n".join(buffer), label=f"Page {number}")
            )
            number += 1
            buffer, size = [], 0
        buffer.append(block)
        size += len(block)
    if buffer:
        pages.append(ParsedPage(number=number, text="\n\n".join(buffer), label=f"Page {number}"))

    return ParsedDocument(
        pages=pages,
        title=title,
        page_mode="estimated",
        metadata={
            "blocks": len(blocks),
            "headings": headings,
            "core_properties": {
                "author": document.core_properties.author or None,
                "subject": document.core_properties.subject or None,
            },
        },
    )
