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
from app.services.chunking import ChunkingConfig, build_chunker
from app.services.embeddings.service import EmbeddingService
from app.services.graph.service import GraphService
from app.services.ingestion import parsers
from app.services.ingestion.storage import DocumentStorage
from app.services.ingestion.validation import detect, enforce_size
from app.services.retrieval.text import search_text
from app.services.tenancy.service import Principal
from app.services.vector import VectorPoint, VectorStore, build_vector_store

logger = get_logger(__name__)


def _indexed_text(document: object, draft: object) -> str:
    """The text a chunk is indexed under: its document name, its section path, then the text.

    Retrieval reads this; citations read the stored content, so a prefix can never appear in a
    quote. A document name is what a question usually uses to identify which of sixty near
    identical contracts it means, and the section path says where inside it to look.
    """
    title = getattr(document, "title", None) or getattr(document, "filename", "") or ""
    sections = list(getattr(draft, "section_path", None) or [])
    header = " · ".join(part for part in [title, " › ".join(sections)] if part)
    body = getattr(draft, "content", "") or ""
    return f"{header}\n{body}" if header else body


class IngestionService:
    def __init__(
        self,
        session: Session,
        settings: Settings,
        storage: DocumentStorage,
        embedder: EmbeddingService | None = None,
        vector_store: VectorStore | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.storage = storage
        self._embedder = embedder
        self._vector_store = vector_store

    @property
    def embedder(self) -> EmbeddingService:
        if self._embedder is None:
            from app.services.embeddings.service import get_embedding_service

            self._embedder = get_embedding_service(self.settings.embedding_model)
        return self._embedder

    @property
    def vector_store(self) -> VectorStore:
        if self._vector_store is None:
            self._vector_store = build_vector_store(self.settings, self.session)
        return self._vector_store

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
            chunk_count, vector_count, embed_ms = self._replace_chunks(document, parsed)

            entities, edges = GraphService(self.session).index_document(document)

            self._set_stage(document, job, DocumentStatus.EMBEDDING, IngestionStage.INDEXING)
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
                "vectors": vector_count,
                "embedding_ms": embed_ms,
                "strategy": self.settings.chunk_strategy,
                "entities": entities,
                "relationships": edges,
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
        # The transaction that failed is aborted: committing on it raises again and
        # the document stays in the stage it died in, which is the one state a
        # processing monitor cannot interpret. Roll back, re-read, then record.
        document_id, job_id = document.id, job.id
        self.session.rollback()
        fresh_document = self.session.get(Document, document_id)
        fresh_job = self.session.get(IngestionJob, job_id)
        if fresh_document is None or fresh_job is None:  # pragma: no cover - deleted mid-ingestion
            return
        fresh_document.status = DocumentStatus.FAILED
        fresh_job.status = IngestionStatus.FAILED
        fresh_job.error_code = code
        fresh_job.error_detail = message[:600]
        fresh_job.finished_at = datetime.now(timezone.utc)
        fresh_job.metrics = {
            **(fresh_job.metrics or {}),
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

    def _replace_chunks(
        self, document: Document, parsed: parsers.ParsedDocument
    ) -> tuple[int, int, float]:
        """Chunk, embed and index one document.

        Parent chunks are stored but not embedded: they exist to give a retrieved
        child its surrounding context, and embedding them would double the vector
        count to no retrieval benefit.
        """
        self.session.execute(delete(Chunk).where(Chunk.document_id == document.id))
        self.vector_store.delete_document(document.organization_id, document.id)

        config = ChunkingConfig(
            strategy=self.settings.chunk_strategy,
            max_chars=self.settings.chunk_size_tokens * self.settings.chars_per_token,
            overlap_chars=self.settings.chunk_overlap_tokens * self.settings.chars_per_token,
        )
        chunker = build_chunker(self.settings.chunk_strategy, embedder=self.embedder)
        drafts = chunker.chunk(parsed.pages, config)

        rows: list[Chunk] = []
        for ordinal, draft in enumerate(drafts):
            row = Chunk(
                # Deterministic id: the same bytes chunked the same way produce the
                # same chunk ids on a re-index, which is what makes re-indexing
                # verifiable rather than merely plausible.
                id=uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    f"aegis:chunk:{document.id}:{self.settings.chunk_strategy}:"
                    f"{ordinal}:{draft.content_hash}",
                ),
                organization_id=document.organization_id,
                document_id=document.id,
                strategy=self.settings.chunk_strategy,
                ordinal=ordinal,
                content=draft.content,
                # What is searched carries the document's own name and the section path the
                # chunk sits under; what is stored and quoted does not. A section chunk saying
                # "The contract runs for twelve months and its total value is EGP 3,350,000"
                # contains no reference at all, so a question naming contract NW-C-2025-005
                # could only match chunks that do not hold the value. That is an indexing
                # defect, not a ranking one, and a reranker would have hidden it.
                search_text=search_text(_indexed_text(document, draft)),
                content_hash=draft.content_hash,
                token_count=draft.token_count,
                page_from=draft.page_from,
                page_to=draft.page_to,
                section_path=draft.section_path,
                metadata_json={
                    "page_mode": parsed.page_mode,
                    "parent_key": draft.parent_key,
                    "is_parent": bool(draft.metadata.get("is_parent")),
                    "is_table": draft.is_table,
                },
            )
            self.session.add(row)
            rows.append(row)
        self.session.flush()

        embeddable = [row for row in rows if not row.metadata_json.get("is_parent")]
        if not embeddable:
            return len(rows), 0, 0.0

        started = time.perf_counter()
        # The same contextual text the lexical index holds, so the two halves of the hybrid
        # search see the document name and section path rather than one seeing it and the
        # other not.
        vectors = self.embedder.embed_texts([row.search_text or row.content for row in embeddable])
        embed_ms = round((time.perf_counter() - started) * 1000, 1)

        self.vector_store.ensure_ready(self.embedder.dimensions)
        written = self.vector_store.upsert(
            [
                VectorPoint(
                    chunk_id=row.id,
                    document_id=document.id,
                    organization_id=document.organization_id,
                    vector=vector,
                    payload={
                        "chunk_id": str(row.id),
                        "page_from": row.page_from,
                        "page_to": row.page_to,
                        "strategy": row.strategy,
                    },
                )
                for row, vector in zip(embeddable, vectors, strict=True)
            ]
        )
        return len(rows), written, embed_ms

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

        # Vectors may live outside the database (Qdrant), so they are removed
        # explicitly before the rows that would cascade.
        try:
            self.vector_store.delete_document(principal.organization_id, document.id)
        except Exception:  # noqa: BLE001 - a store outage must not block a delete
            logger.warning("vector_delete_failed", document_id=str(document.id))
        # Edges supported by this document go with it; relationships cascade from
        # the chunk, and this removes the rows before that cascade happens.
        GraphService(self.session).forget_document(principal.organization_id, document.id)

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
