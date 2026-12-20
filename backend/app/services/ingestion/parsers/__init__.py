"""Parser dispatch.

The format is decided by :func:`app.services.ingestion.validation.detect`, which
reads the bytes; this module only maps a detected kind to its parser.
"""

from __future__ import annotations

from collections.abc import Callable

from app.services.ingestion.parsers import docx as docx_parser
from app.services.ingestion.parsers import pdf as pdf_parser
from app.services.ingestion.parsers import text as text_parser
from app.services.ingestion.parsers import xlsx as xlsx_parser
from app.services.ingestion.parsers.base import (
    EmptyDocumentError,
    EncryptedDocumentError,
    OcrUnavailableError,
    ParsedDocument,
    ParsedPage,
    ParseError,
)

PARSERS: dict[str, Callable[[bytes], ParsedDocument]] = {
    "pdf": pdf_parser.parse,
    "docx": docx_parser.parse,
    "xlsx": xlsx_parser.parse_xlsx,
    "csv": xlsx_parser.parse_csv,
    "txt": text_parser.parse,
}

__all__ = [
    "PARSERS",
    "EmptyDocumentError",
    "EncryptedDocumentError",
    "OcrUnavailableError",
    "ParseError",
    "ParsedDocument",
    "ParsedPage",
    "ocr_available",
]

ocr_available = pdf_parser.ocr_available
