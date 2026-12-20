"""Shared parser types and errors."""

from __future__ import annotations

from dataclasses import dataclass, field


class ParseError(Exception):
    """A document could not be turned into text.

    ``code`` is a stable machine value the API and the processing monitor show to
    the user, so a failure is explained rather than appearing as a stuck job.
    """

    code = "parse_failed"
    message = "The document could not be parsed."

    def __init__(self, message: str | None = None, *, code: str | None = None) -> None:
        super().__init__(message or self.message)
        self.message = message or self.message
        self.code = code or self.code


class EncryptedDocumentError(ParseError):
    code = "document_encrypted"
    message = "The document is password-protected and cannot be read."


class EmptyDocumentError(ParseError):
    code = "document_empty"
    message = "No text could be extracted from the document."


class OcrUnavailableError(ParseError):
    code = "ocr_unavailable"
    message = "This document is a scan and no OCR engine is installed on the server."


@dataclass
class ParsedPage:
    number: int
    text: str
    label: str | None = None
    is_scanned: bool = False
    ocr_applied: bool = False


@dataclass
class ParsedDocument:
    pages: list[ParsedPage]
    title: str | None = None
    #: ``exact`` for a PDF (pages are the file's pages), ``sheet`` for a
    #: spreadsheet (one page per sheet), ``estimated`` for a flow document where
    #: page boundaries are derived from length. The citation engine reports this
    #: so a page number is never presented as more precise than it is.
    page_mode: str = "exact"
    metadata: dict = field(default_factory=dict)

    @property
    def text_length(self) -> int:
        return sum(len(page.text) for page in self.pages)
