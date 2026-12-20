"""An Arabic scan, read end to end.

The Arabic language pack is not installed on the development machine and is installed in the
CI image, so these tests skip locally and run there. That is stated rather than hidden: a
test that only ever skips is not evidence, and the CI job is where the evidence is produced.

The fixture is a real scan in the only sense that matters here: a page of Arabic text
rendered to an image and saved as a PDF with no text layer, so the only way to read it is
OCR. It was produced from the corpus letter, which means the assertions can be about what
the letter actually says.
"""

from __future__ import annotations

import pathlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.ingestion.parsers.ocr import available_languages, recognise
from tests.conftest import requires_db

pytestmark = pytest.mark.integration

FIXTURES = pathlib.Path(__file__).resolve().parents[2] / "sample_data" / "fixtures"
SCANNED = FIXTURES / "supplier-letter-alnoor-ar-scanned.pdf"

needs_arabic = pytest.mark.skipif(
    "ara" not in available_languages(),
    reason="the tesseract Arabic language pack is not installed on this host",
)


def test_the_scan_fixture_really_has_no_text_layer() -> None:
    """Without this, an OCR test could pass by reading a text layer that was never there."""
    import pymupdf

    document = pymupdf.open(SCANNED)
    assert document.page_count == 1
    assert document[0].get_text().strip() == ""


@needs_arabic
def test_a_scanned_arabic_page_is_read_as_arabic() -> None:
    import pymupdf

    page = pymupdf.open(SCANNED)[0]
    text = recognise(page, languages="ara+eng")
    assert any("\u0600" <= character <= "\u06ff" for character in text), text[:200]
    found = [
        token
        for token in ("شاحنة", "الغرامة", "غرامات", "التسليم", "النور", "العقد")
        if token in text
    ]
    assert len(found) >= 3, f"only {found} from {text[:400]}"


@needs_arabic
@requires_db
def test_a_scanned_arabic_document_becomes_readable_to_the_register(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    with SCANNED.open("rb") as handle:
        uploaded = api.post(
            "/api/v1/documents",
            headers=owner["headers"],
            files={"file": (SCANNED.name, handle, "application/pdf")},
            data={"document_type": "supplier_report"},
        )
    assert uploaded.status_code == 201, uploaded.text

    # The scan becomes stored Arabic text, which is the claim this test makes.
    from app.db.models import Chunk, Document

    document = (
        db.execute(select(Document).where(Document.filename == SCANNED.name)).scalars().first()
    )
    assert document is not None
    chunks = list(db.execute(select(Chunk).where(Chunk.document_id == document.id)).scalars())
    assert chunks
    stored = "\n".join(chunk.content for chunk in chunks)
    assert any("\u0600" <= character <= "\u06ff" for character in stored), stored[:200]
    assert "شاحنة" in stored

    built = api.post("/api/v1/risks/register", headers=owner["headers"])
    assert built.status_code == 200, built.text
    body = built.json()
    # Read, not unread: the Arabic pass finds the counts the letter states. The penalty
    # percentage is NOT found from this scan, because OCR read "2%" as "962" and repairing
    # that would mean inventing a value. That is recorded in docs/ARABIC.md rather than
    # papered over, and this test asserts the smaller true claim.
    assert body["documents_without_facts"] == 0, body
