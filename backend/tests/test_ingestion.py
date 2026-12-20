"""Ingestion: validation, parsing, chunking, failure and deletion.

Every test here runs against a real PostgreSQL and a temporary storage root, with
the pipeline executed inline so the assertions describe a finished document
rather than a race.
"""

from __future__ import annotations

import io
import pathlib
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document, DocumentPage, IngestionJob
from app.db.models.enums import DocumentStatus, IngestionStatus
from app.services.ingestion.parsers.pdf import ocr_available
from app.services.ingestion.recovery import mark_interrupted
from tests.conftest import TEST_DB_URL, make_settings, requires_db

pytestmark = [pytest.mark.integration, requires_db]

CORPUS = pathlib.Path(__file__).resolve().parents[2] / "sample_data" / "corpus"


def upload(api: TestClient, headers: dict[str, str], path: pathlib.Path, **form: str):
    with path.open("rb") as handle:
        return api.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": (path.name, handle, "application/octet-stream")},
            data={"document_type": form.get("document_type", "other")},
        )


@pytest.fixture(scope="module", autouse=True)
def _corpus_exists() -> None:
    if not CORPUS.exists() or not any(CORPUS.iterdir()):
        pytest.skip("sample corpus missing; run scripts/generate_corpus.py")


def test_pdf_upload_is_indexed_with_page_accurate_text(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    response = upload(
        api,
        owner["headers"],
        CORPUS / "contract-alnoor-logistics-2025.pdf",
        document_type="contract",
    )
    assert response.status_code == 201, response.text
    document_id = response.json()["document"]["id"]

    detail = api.get(f"/api/v1/documents/{document_id}", headers=owner["headers"]).json()
    assert detail["status"] == "indexed"
    assert detail["page_count"] >= 1
    assert detail["job"]["status"] == "succeeded"
    assert detail["job"]["metrics"]["chunks"] >= 1

    pages = api.get(f"/api/v1/documents/{document_id}/pages", headers=owner["headers"]).json()
    assert pages[0]["page_number"] == 1
    assert "Al-Noor Logistics" in pages[0]["text"]
    assert pages[0]["is_scanned"] is False

    # The penalty clause is on a known page, and the page that carries it says so.
    penalty_pages = [
        page["page_number"] for page in pages if "2% of the monthly contract value" in page["text"]
    ]
    assert penalty_pages, "the penalty clause should appear in the extracted text"


def test_docx_upload_preserves_sections_and_marks_estimated_pages(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    response = upload(api, owner["headers"], CORPUS / "supplier-report-alnoor-q3-2025.docx")
    assert response.status_code == 201, response.text
    document_id = response.json()["document"]["id"]

    detail = api.get(f"/api/v1/documents/{document_id}", headers=owner["headers"]).json()
    assert detail["status"] == "indexed"
    assert detail["extra"]["page_mode"] == "estimated"

    pages = api.get(f"/api/v1/documents/{document_id}/pages", headers=owner["headers"]).json()
    text = "\n".join(page["text"] for page in pages)
    assert "90.0%" in text
    assert "Compliance" in text


def test_xlsx_upload_uses_sheets_as_pages(api: TestClient, register_org) -> None:
    owner = register_org()
    response = upload(
        api,
        owner["headers"],
        CORPUS / "financial-summary-2025-q3.xlsx",
        document_type="financial_report",
    )
    assert response.status_code == 201, response.text
    document_id = response.json()["document"]["id"]

    detail = api.get(f"/api/v1/documents/{document_id}", headers=owner["headers"]).json()
    assert detail["status"] == "indexed"
    assert detail["extra"]["page_mode"] == "sheet"

    pages = api.get(f"/api/v1/documents/{document_id}/pages", headers=owner["headers"]).json()
    labels = [page["label"] for page in pages]
    assert "Q3 Summary" in labels
    assert any("1264300" in page["text"] for page in pages)


def test_csv_and_txt_upload(api: TestClient, register_org) -> None:
    owner = register_org()
    for name in ("compliance-certificates-2025.csv", "safety-policy-2025-03-conveyors.txt"):
        response = upload(api, owner["headers"], CORPUS / name)
        assert response.status_code == 201, response.text
        detail = api.get(
            f"/api/v1/documents/{response.json()['document']['id']}", headers=owner["headers"]
        ).json()
        assert detail["status"] == "indexed", name


@pytest.mark.skipif(not ocr_available(), reason="tesseract is not installed")
def test_scanned_pdf_is_ocrd_and_indexed(api: TestClient, register_org) -> None:
    owner = register_org()
    response = upload(api, owner["headers"], CORPUS / "incident-report-2025-040-scanned.pdf")
    assert response.status_code == 201, response.text
    document_id = response.json()["document"]["id"]

    detail = api.get(f"/api/v1/documents/{document_id}", headers=owner["headers"]).json()
    assert detail["status"] == "indexed", detail["job"]

    pages = api.get(f"/api/v1/documents/{document_id}/pages", headers=owner["headers"]).json()
    assert pages[0]["is_scanned"] is True
    assert pages[0]["ocr_applied"] is True

    text = " ".join(pages[0]["text"].split())
    # The passage must be quotable: no dropped letters, no glued words, and the
    # right year - a citation that quotes "2026" from a 2025 incident is a
    # fabricated citation even though the OCR produced it.
    assert "On 2 December 2025 a pallet fell from racking in bay 4 during unloading." in text
    assert "No injuries were reported." in text
    assert "The rack was found to have a missing safety pin." in text
    assert "4during" not in text
    assert "Noinjuries" not in text
    assert "2026" not in text


def test_a_file_whose_bytes_do_not_match_its_name_is_refused(
    api: TestClient, register_org, db: Session, storage_root
) -> None:
    owner = register_org()
    before = sorted(path for path in storage_root.rglob("*") if path.is_file())

    response = api.post(
        "/api/v1/documents",
        headers=owner["headers"],
        files={
            "file": ("pretend.pdf", io.BytesIO(b"this is plain text, not a pdf"), "application/pdf")
        },
    )
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_file_type"

    # Nothing was stored and no document row was created.
    after = sorted(path for path in storage_root.rglob("*") if path.is_file())
    assert before == after
    assert db.execute(select(Document)).scalars().all() == []


def test_an_oversized_upload_is_refused_before_storage(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    payload = b"%PDF-1.4\n" + b"0" * (51 * 1024 * 1024)
    response = api.post(
        "/api/v1/documents",
        headers=owner["headers"],
        files={"file": ("big.pdf", io.BytesIO(payload), "application/pdf")},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    assert db.execute(select(Document)).scalars().all() == []


def test_duplicate_content_is_detected_by_sha256(api: TestClient, register_org) -> None:
    owner = register_org()
    path = CORPUS / "contract-horizon-packaging-2025.pdf"
    first = upload(api, owner["headers"], path)
    assert first.status_code == 201
    second = upload(api, owner["headers"], path)
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "conflict"
    assert first.json()["document"]["id"] in second.json()["error"]["details"][0]["reason"]


def test_deleting_a_document_removes_every_trace(
    api: TestClient, register_org, db: Session, storage_root
) -> None:
    owner = register_org()
    response = upload(api, owner["headers"], CORPUS / "incident-report-2025-017-conveyor.pdf")
    document_id = response.json()["document"]["id"]

    files_before = [path for path in storage_root.rglob("*") if path.is_file()]
    assert files_before, "the uploaded file should exist in storage"
    assert db.execute(
        select(DocumentPage).where(DocumentPage.document_id == uuid.UUID(document_id))
    ).first()
    assert db.execute(select(Chunk).where(Chunk.document_id == uuid.UUID(document_id))).first()

    deleted = api.delete(f"/api/v1/documents/{document_id}", headers=owner["headers"])
    assert deleted.status_code == 204

    assert api.get(f"/api/v1/documents/{document_id}", headers=owner["headers"]).status_code == 404
    assert (
        db.execute(
            select(DocumentPage).where(DocumentPage.document_id == uuid.UUID(document_id))
        ).first()
        is None
    )
    assert (
        db.execute(select(Chunk).where(Chunk.document_id == uuid.UUID(document_id))).first() is None
    )
    assert (
        db.execute(
            select(IngestionJob).where(IngestionJob.document_id == uuid.UUID(document_id))
        ).first()
        is None
    )
    assert [path for path in storage_root.rglob("*") if path.is_file()] == []


def test_an_encrypted_pdf_fails_with_a_visible_reason_and_can_be_retried(
    api: TestClient, register_org, db: Session
) -> None:
    import pymupdf

    owner = register_org()

    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Confidential contract text")
    encrypted = io.BytesIO()
    document.save(
        encrypted, encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="user"
    )
    document.close()
    encrypted.seek(0)

    response = api.post(
        "/api/v1/documents",
        headers=owner["headers"],
        files={"file": ("locked.pdf", encrypted, "application/pdf")},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["document"]["status"] == "failed"

    job = api.get(f"/api/v1/ingestion/jobs/{body['job']['id']}", headers=owner["headers"]).json()
    assert job["status"] == "failed"
    assert job["error_code"] == "document_encrypted"
    assert "password-protected" in job["error_detail"]
    assert job["stage"] == "parsing"

    retry = api.post(f"/api/v1/ingestion/jobs/{body['job']['id']}/retry", headers=owner["headers"])
    assert retry.status_code == 202
    assert retry.json()["attempt"] == 2
    assert retry.json()["status"] == "failed"


def test_jobs_are_listed_with_their_state(api: TestClient, register_org) -> None:
    owner = register_org()
    upload(api, owner["headers"], CORPUS / "safety-policy-2025-03-conveyors.txt")
    jobs = api.get("/api/v1/ingestion/jobs", headers=owner["headers"]).json()
    assert jobs["meta"]["total"] >= 1
    assert jobs["items"][0]["status"] in {"succeeded", "failed", "queued", "running"}


def test_document_list_filters_by_status_and_query(api: TestClient, register_org) -> None:
    owner = register_org()
    upload(api, owner["headers"], CORPUS / "contract-alnoor-logistics-2025.pdf")
    upload(api, owner["headers"], CORPUS / "safety-policy-2025-03-conveyors.txt")

    indexed = api.get("/api/v1/documents?status=indexed", headers=owner["headers"]).json()
    assert indexed["meta"]["total"] == 2

    filtered = api.get("/api/v1/documents?q=alnoor", headers=owner["headers"]).json()
    assert filtered["meta"]["total"] == 1
    assert "alnoor" in filtered["items"][0]["filename"]


def test_a_sentence_repeated_inside_one_chunk_does_not_abort_the_document(
    api: TestClient, register_org, db: Session
) -> None:
    """A duplicate edge must not cost the whole document.

    The extraction pass can produce the same (subject, predicate, object) twice for
    one chunk - a running header repeated on a page, a sentence repeated in a
    section. The unique constraint then rejected the second row and the document
    died mid-ingestion with a 500. This is the incident report that did it.
    """
    owner = register_org()
    response = upload(api, owner["headers"], CORPUS / "incident-report-2025-023-forklift.pdf")
    assert response.status_code == 201, response.text
    document_id = response.json()["document"]["id"]

    db.expire_all()
    document = db.get(Document, uuid.UUID(document_id))
    assert document is not None
    assert document.status is DocumentStatus.INDEXED, document.status
    assert document.status is not DocumentStatus.CHUNKING


def test_a_crash_mid_ingestion_leaves_a_failed_document_not_a_stuck_one(
    api: TestClient, register_org, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The failure must be recorded on a session that can still commit.

    Recording it on the aborted transaction raised a second exception, so the
    request returned 500 and the document stayed in "chunking" forever: the one
    state a processing monitor cannot interpret.
    """
    from sqlalchemy import text

    from app.services.graph.service import GraphService

    def explode(self, document):  # noqa: ANN001, ARG001 - signature is the point
        # Leave the transaction aborted the way a failed flush does in production,
        # then raise: recording the failure on this session is what used to explode.
        self.session.execute(text("SELECT 1 / 0"))

    monkeypatch.setattr(GraphService, "index_document", explode)
    owner = register_org()
    response = upload(api, owner["headers"], CORPUS / "incident-report-2025-023-forklift.pdf")
    assert response.status_code == 201, response.text
    document_id = response.json()["document"]["id"]

    db.expire_all()
    document = db.get(Document, uuid.UUID(document_id))
    assert document is not None
    assert document.status is DocumentStatus.FAILED

    job = db.execute(
        select(IngestionJob).where(IngestionJob.document_id == document.id)
    ).scalar_one()
    assert job.status is IngestionStatus.FAILED
    assert job.error_code == "internal_error"
    assert "division by zero" in (job.error_detail or "")


def test_a_document_left_mid_ingestion_is_marked_failed_at_startup(
    api: TestClient, register_org, db: Session
) -> None:
    """A restart must not leave a document looking busy forever."""
    owner = register_org()
    response = upload(api, owner["headers"], CORPUS / "incident-report-2025-023-forklift.pdf")
    assert response.status_code == 201, response.text
    document = db.get(Document, uuid.UUID(response.json()["document"]["id"]))
    job = db.execute(
        select(IngestionJob).where(IngestionJob.document_id == document.id)
    ).scalar_one()

    # What a killed process leaves behind: a stage, no worker.
    document.status = DocumentStatus.CHUNKING
    job.status = IngestionStatus.RUNNING
    db.commit()

    # The test session holds an open transaction the sweep cannot see, so the sweep
    # is handed that session; startup calls it with none and opens its own scope.
    repaired = mark_interrupted(make_settings(db={"url": TEST_DB_URL}), session=db)  # type: ignore[arg-type]
    assert repaired >= 1

    db.expire_all()
    document = db.get(Document, document.id)
    job = db.get(IngestionJob, job.id)
    assert document is not None and job is not None
    assert document.status is DocumentStatus.FAILED
    assert job.status is IngestionStatus.FAILED
    assert job.error_code == "interrupted"
