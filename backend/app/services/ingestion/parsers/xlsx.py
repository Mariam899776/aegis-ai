"""XLSX and CSV parsing.

Each worksheet becomes one page, labelled with the sheet name, so a citation says
"sheet Safety Incidents" rather than an invented page number. Rows are rendered
with their header repeated as a leading line on every chunk, which is what keeps
a table answer readable after chunking.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence

from openpyxl import load_workbook

from app.services.ingestion.parsers.base import (
    EmptyDocumentError,
    ParsedDocument,
    ParsedPage,
    ParseError,
)

MAX_ROWS_PER_PAGE = 2000


def _row_to_text(values: Sequence[object]) -> str:
    return " | ".join("" if value is None else str(value) for value in values).rstrip(" |")


def parse_xlsx(data: bytes) -> ParsedDocument:
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ParseError("The XLSX could not be opened.", code="xlsx_unreadable") from exc

    pages: list[ParsedPage] = []
    for number, sheet in enumerate(workbook.worksheets, start=1):
        lines: list[str] = []
        header: str | None = None
        for index, row in enumerate(sheet.iter_rows(values_only=True), start=1):
            if index > MAX_ROWS_PER_PAGE:
                lines.append(f"[truncated at {MAX_ROWS_PER_PAGE} rows]")
                break
            text = _row_to_text(list(row))
            if not text.strip():
                continue
            if header is None:
                header = text
                lines.append(text)
            else:
                lines.append(text)
        if lines:
            pages.append(
                ParsedPage(
                    number=number, text="\n".join(lines), label=sheet.title or f"Sheet {number}"
                )
            )

    workbook.close()
    if not pages:
        raise EmptyDocumentError()

    return ParsedDocument(
        pages=pages,
        title=None,
        page_mode="sheet",
        metadata={"sheets": [page.label for page in pages]},
    )


def parse_csv(data: bytes) -> ParsedDocument:
    for encoding in ("utf-8-sig", "cp1256", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover - detect() already proved it decodes
        raise ParseError("The CSV could not be decoded.", code="csv_unreadable")

    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as exc:
        raise ParseError("The CSV could not be parsed.", code="csv_unreadable") from exc

    lines = [_row_to_text(row) for row in rows if any(cell.strip() for cell in row)]
    if not lines:
        raise EmptyDocumentError()

    pages: list[ParsedPage] = []
    number = 1
    for start in range(0, len(lines), MAX_ROWS_PER_PAGE):
        block = lines[start : start + MAX_ROWS_PER_PAGE]
        pages.append(
            ParsedPage(
                number=number, text="\n".join(block), label=f"Rows {start + 1}-{start + len(block)}"
            )
        )
        number += 1

    return ParsedDocument(
        pages=pages,
        title=None,
        page_mode="sheet",
        metadata={"rows": len(lines), "encoding": encoding},
    )
