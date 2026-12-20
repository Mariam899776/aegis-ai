"""PDF parsing with PyMuPDF, and OCR only where it is needed.

Digital PDFs yield text per page directly. A page whose text layer is empty but
which contains images is a scan: it is rendered at 200 dpi and passed to
Tesseract. If Tesseract is not installed the document fails with
``ocr_unavailable`` rather than being accepted with an empty page, because an
empty page that looks successful is worse than a clear failure.
"""

from __future__ import annotations

import shutil

import pymupdf

from app.services.ingestion.parsers.base import (
    EmptyDocumentError,
    EncryptedDocumentError,
    OcrUnavailableError,
    ParsedDocument,
    ParsedPage,
    ParseError,
)

#: Below this many characters a page is treated as having no usable text layer.
MIN_TEXT_CHARS = 40
OCR_DPI = 200


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def _ocr_page(page: pymupdf.Page) -> str:
    import io

    import pytesseract
    from PIL import Image

    pixmap = page.get_pixmap(dpi=OCR_DPI)
    image = Image.open(io.BytesIO(pixmap.tobytes("png")))
    return pytesseract.image_to_string(image)


def parse(data: bytes) -> ParsedDocument:
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001 - any failure here is a bad PDF
        raise ParseError("The PDF could not be opened.", code="pdf_unreadable") from exc

    if document.needs_pass:
        raise EncryptedDocumentError()

    pages: list[ParsedPage] = []
    try:
        for index in range(document.page_count):
            page: pymupdf.Page = document.load_page(index)
            page_number = index + 1
            text = page.get_text("text").strip()
            scanned = len(text) < MIN_TEXT_CHARS and bool(page.get_images())
            ocr_applied = False
            if scanned:
                if not ocr_available():
                    raise OcrUnavailableError(
                        f"Page {page_number} has no text layer and OCR is not "
                        "installed on this server."
                    )
                text = _ocr_page(page).strip()
                ocr_applied = True
            pages.append(
                ParsedPage(
                    number=page_number,
                    text=text,
                    label=f"Page {page_number}",
                    is_scanned=scanned,
                    ocr_applied=ocr_applied,
                )
            )
        metadata = dict(document.metadata or {})
        page_count = document.page_count
    finally:
        document.close()

    if not any(page.text for page in pages):
        raise EmptyDocumentError()

    return ParsedDocument(
        pages=pages,
        title=(metadata.get("title") or "").strip() or None,
        page_mode="exact",
        metadata={
            "page_count": page_count,
            "pdf_metadata": {key: value for key, value in metadata.items() if value},
            "ocr_pages": [page.number for page in pages if page.ocr_applied],
        },
    )
