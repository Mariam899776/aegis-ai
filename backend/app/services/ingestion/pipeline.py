"""The ingestion pipeline.

Stages, in order: validate -> parse (with OCR where a page has no text layer) ->
chunk -> index. Each stage updates the document's status and the job's stage and
commits, so the processing monitor shows real progress rather than a spinner.

A failure at any stage records the stage, a stable error code and a message the
user can read, marks the document ``failed`` and leaves the previous attempt's
rows alone. Nothing is silently swallowed, and a retry creates a new job row so
the history of attempts survives.
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ConflictError, NotFoundError
from app.core.logging import get_logger
from app.db.models import (
    Chunk,
    Document,
    DocumentPage,
    DocumentStatus,
    DocumentType,
    IngestionJob,
    IngestionStage,
    IngestionStatus,
)
from app.services import audit
from app.services.ingestion import parsers
from app.services.ingestion.chunking import STRATEGY, chunk_pages
from app.services.ingestion.storage import DocumentStorage
from app.services.ingestion.validation import detect, enforce_size
from app.services.tenancy.service import Principal

logger = get_logger(__name__)


class IngestionService:
    def __init__(self, session: Session, settings: Settings, storage: DocumentStorage) -> None:
        self.session = session
        self.settings = settings
        self.storage = storage

    # -- upload ------------------------------------------------------------
    def create_document(
        self,
        principal: Principal,
        *,
        filename: str,
        content_type: str,
        data: bytes,
        document_type: DocumentType = DocumentType.OTHER,
        title: str | None = None,
    ) -> tuple[Document, IngestionJob]:
        principal.require("documents:write")

        enforce_size(data, self.settings.security.max_upload_bytes)
        detected = detect(data, filename)

        import hashlib

        sha256 = hashlib.sha256(data).hexdigest()
        existing = self.session.execute(
            select(Document).where(
                Document.organization_id == principal.organization_id,
                Document.sha256 == sha256,
                Document.deleted_at.is_(None),
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ConflictError(
                f"This file is already in the library as {existing.filename}.",
                details=[{"field": "file", "reason": str(existing.id)}],
            )

        key = self.storage.key_for(principal.organization_id, sha256, detected.extension)
        self.storage.save(key, data)

        document = Document(
            organization_id=principal.organization_id,
            filename=filename,
            content_type=content_type or "application/octet-stream",
            byte_size=len(data),
            sha256=sha256,
            document_type=document_type,
            status=DocumentStatus.UPLOADED,
            title=title,
            storage_key=key,
            uploaded_by=principal.user_id,
            extra={"detected_kind": detected.kind},
        )
        self.session.add(document)
        self.session.flush()

        job = IngestionJob(
            organization_id=principal.organization_id,
            document_id=document.id,
            status=IngestionStatus.QUEUED,
            stage=IngestionStage.QUEUED,
            attempt=1,
        )
        self.session.add(job)
        audit.record(
            self.session,
            action="document.upload",
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            resource_type="document",
            resource_id=document.id,
            request_id=principal.request_id,
            ip_address=principal.ip_address,
            details={"filename": filename, "bytes": len(data), "sha256": sha256},
        )
        self.session.commit()
        return document, job

    # -- processing --------------------------------------------------------
    def process(self, job_id: uuid.UUID) -> None:
        """Run one job to completion. Safe to call from a worker thread."""
        job = self.session.get(IngestionJob, job_id)
        if job is None:
            logger.warning("ingestion_job_missing", job_id=str(job_id))
            return
        document = self.session.get(Document, job.document_id)
        if document is None or document.deleted_at is not None:
            return

        started = time.perf_counter()
        job.status = IngestionStatus.RUNNING
        job.started_at = datetime.now(timezone.utc)
        self.session.commit()

        try:
            self._set_stage(document, job, DocumentStatus.VALIDATING, IngestionStage.VALIDATING)

            data = self.storage.read(document.storage_key or "")
            kind = (document.extra or {}).get("detected_kind") or detect(
                data, document.filename
            ).kind
            enforce_size(data, self.settings.security.max_upload_bytes)

            self._set_stage(document, job, DocumentStatus.PARSING, IngestionStage.PARSING)
            parser = parsers.PARSERS[kind]
            parsed = (
                parser(data, ocr_languages=self.settings.ocr_languages)  # type: ignore[call-arg]
                if kind == "pdf"
                else parser(data)
            )

            self._set_stage(document, job, DocumentStatus.CHUNKING, IngestionStage.CHUNKING)
            self._replace_pages(document, parsed)
            chunk_count = self._replace_chunks(document, parsed)

            self._set_stage(document, job, DocumentStatus.INDEXED, IngestionStage.INDEXING)
            document.page_count = len(parsed.pages)
            document.title = document.title or parsed.title
            document.extra = {
                **(document.extra or {}),
                "page_mode": parsed.page_mode,
                "parser": kind,
                **(parsed.metadata or {}),
            }
            document.status = DocumentStatus.INDEXED

            job.status = IngestionStatus.SUCCEEDED
            job.stage = IngestionStage.DONE
            job.finished_at = datetime.now(timezone.utc)
            job.error_code = None
            job.error_detail = None
            job.metrics = {
                "pages": len(parsed.pages),
                "chunks": chunk_count,
                "characters": parsed.text_length,
                "ocr_pages": len([page for page in parsed.pages if page.ocr_applied]),
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            }
            self.session.commit()
            logger.info(
                "ingestion_succeeded",
                document_id=str(document.id),
                pages=len(parsed.pages),
                chunks=chunk_count,
            )
        except parsers.ParseError as exc:
            self._fail(document, job, exc.code, exc.message, started)
        except Exception as exc:  # noqa: BLE001 - any unexpected failure is recorded
            logger.exception("ingestion_failed", document_id=str(document.id))
            self._fail(document, job, "internal_error", str(exc)[:400], started)

    def _set_stage(
        self,
        document: Document,
        job: IngestionJob,
        status: DocumentStatus,
        stage: IngestionStage,
    ) -> None:
        document.status = status
        job.stage = stage
        self.session.commit()

    def _fail(
        self, document: Document, job: IngestionJob, code: str, message: str, started: float
    ) -> None:
        document.status = DocumentStatus.FAILED
        job.status = IngestionStatus.FAILED
        job.error_code = code
        job.error_detail = message[:600]
        job.finished_at = datetime.now(timezone.utc)
        job.metrics = {
            **(job.metrics or {}),
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        }
        self.session.commit()

    def _replace_pages(self, document: Document, parsed: parsers.ParsedDocument) -> None:
        self.session.execute(delete(DocumentPage).where(DocumentPage.document_id == document.id))
        for page in parsed.pages:
            self.session.add(
                DocumentPage(
                    organization_id=document.organization_id,
                    document_id=document.id,
                    page_number=page.number,
                    label=page.label,
                    text=page.text,
                    char_count=len(page.text),
                    is_scanned=page.is_scanned,
                    ocr_applied=page.ocr_applied,
                )
            )
        self.session.flush()

    def _replace_chunks(self, document: Document, parsed: parsers.ParsedDocument) -> int:
        self.session.execute(delete(Chunk).where(Chunk.document_id == document.id))
        drafts = chunk_pages(parsed.pages)
        for ordinal, draft in enumerate(drafts):
            self.session.add(
                Chunk(
                    organization_id=document.organization_id,
                    document_id=document.id,
                    strategy=STRATEGY,
                    ordinal=ordinal,
                    content=draft.content,
                    content_hash=draft.content_hash,
                    token_count=draft.token_count,
                    page_from=draft.page_from,
                    page_to=draft.page_to,
                    section_path=draft.section_path,
                    metadata_json={"page_mode": parsed.page_mode},
                )
            )
        self.session.flush()
        return len(drafts)

    # -- retry and delete --------------------------------------------------
    def retry(self, principal: Principal, job_id: uuid.UUID) -> IngestionJob:
        principal.require("documents:write")
        job = self.session.get(IngestionJob, job_id)
        if job is None or job.organization_id != principal.organization_id:
            raise NotFoundError("Job not found.")
        if job.status is IngestionStatus.RUNNING:
            raise ConflictError("This job is still running.")

        document = self.session.get(Document, job.document_id)
        if document is None:
            raise NotFoundError("Document not found.")

        attempt = int(
            self.session.execute(
                select(func.coalesce(func.max(IngestionJob.attempt), 0)).where(
                    IngestionJob.document_id == document.id
                )
            ).scalar_one()
        )
        new_job = IngestionJob(
            organization_id=principal.organization_id,
            document_id=document.id,
            status=IngestionStatus.QUEUED,
            stage=IngestionStage.QUEUED,
            attempt=attempt + 1,
        )
        self.session.add(new_job)
        document.status = DocumentStatus.UPLOADED
        audit.record(
            self.session,
            action="document.reprocess",
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            resource_type="document",
            resource_id=document.id,
            request_id=principal.request_id,
        )
        self.session.commit()
        return new_job

    def delete_document(self, principal: Principal, document_id: uuid.UUID) -> None:
        document = self.session.get(Document, document_id)
        if document is None or document.organization_id != principal.organization_id:
            raise NotFoundError("Document not found.")

        storage_key = document.storage_key
        pages = int(
            self.session.execute(
                select(func.count())
                .select_from(DocumentPage)
                .where(DocumentPage.document_id == document.id)
            ).scalar_one()
        )
        chunks = int(
            self.session.execute(
                select(func.count()).select_from(Chunk).where(Chunk.document_id == document.id)
            ).scalar_one()
        )

        # Deleting the document cascades to pages, chunks, jobs and permissions.
        self.session.delete(document)
        audit.record(
            self.session,
            action="document.delete",
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            resource_type="document",
            resource_id=document_id,
            request_id=principal.request_id,
            details={"pages": pages, "chunks": chunks},
        )
        self.session.commit()

        if storage_key:
            self.storage.delete(storage_key)

    def list_documents(
        self,
        principal: Principal,
        *,
        limit: int,
        offset: int,
        status: DocumentStatus | None = None,
        document_type: DocumentType | None = None,
        query: str | None = None,
    ) -> tuple[list[Document], int]:
        base = select(Document).where(
            Document.organization_id == principal.organization_id, Document.deleted_at.is_(None)
        )
        if status is not None:
            base = base.where(Document.status == status)
        if document_type is not None:
            base = base.where(Document.document_type == document_type)
        if query:
            pattern = f"%{query.strip()}%"
            base = base.where(Document.filename.ilike(pattern) | Document.title.ilike(pattern))

        total = int(
            self.session.execute(select(func.count()).select_from(base.subquery())).scalar_one()
        )
        rows = list(
            self.session.execute(
                base.order_by(Document.created_at.desc()).limit(limit).offset(offset)
            ).scalars()
        )
        return rows, total
