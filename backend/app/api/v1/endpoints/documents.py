"""Document management: upload, list, read, delete, reprocess, permissions.

Every route resolves the document inside the caller's organization and, for
reads, through :class:`DocumentAccessService`, so document-level permissions from
Milestone 2 apply to the whole surface rather than to two endpoints.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_permissions
from app.core.errors import NotFoundError
from app.db.models import Chunk, Document, DocumentPage, IngestionJob
from app.db.models.enums import DocumentPermissionLevel, DocumentStatus, DocumentType
from app.schemas.common import Page, PageMeta
from app.schemas.documents import (
    ChunkOut,
    DocumentDetail,
    DocumentOut,
    DocumentPageOut,
    DocumentPermissionOut,
    DocumentPermissionsOut,
    DocumentPermissionsUpdate,
    IngestionJobOut,
    UploadResponse,
)
from app.services.ingestion.pipeline import IngestionService
from app.services.ingestion.storage import DocumentStorage
from app.services.tenancy.documents import DocumentAccessService
from app.services.tenancy.service import Principal, TenancyService

router = APIRouter(prefix="/documents", tags=["documents"])


def get_document_access(session: Session = Depends(get_session)) -> DocumentAccessService:
    return DocumentAccessService(session)


def get_ingestion(request: Request, session: Session = Depends(get_session)) -> IngestionService:
    storage: DocumentStorage = request.app.state.storage
    return IngestionService(session, request.app.state.settings, storage)


def _latest_job(session: Session, document_id: uuid.UUID) -> IngestionJob | None:
    return session.execute(
        select(IngestionJob)
        .where(IngestionJob.document_id == document_id)
        .order_by(IngestionJob.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()


@router.post(
    "",
    response_model=UploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a document and queue it for processing",
)
def upload_document(
    request: Request,
    file: UploadFile = File(..., description="PDF, DOCX, XLSX, CSV or TXT"),
    document_type: DocumentType = Form(DocumentType.OTHER),
    title: str | None = Form(None),
    principal: Principal = Depends(require_permissions("documents:write")),
    ingestion: IngestionService = Depends(get_ingestion),
) -> UploadResponse:
    data = file.file.read()
    document, job = ingestion.create_document(
        principal,
        filename=file.filename or "upload",
        content_type=file.content_type or "application/octet-stream",
        data=data,
        document_type=document_type,
        title=title,
    )
    request.app.state.runner.enqueue(job.id, session=ingestion.session)
    return UploadResponse(
        document=DocumentOut.model_validate(document),
        job=IngestionJobOut.model_validate(job),
    )


@router.get("", response_model=Page[DocumentOut], summary="List documents in the organization")
def list_documents(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: DocumentStatus | None = Query(default=None, alias="status"),
    document_type: DocumentType | None = None,
    q: str | None = Query(default=None, max_length=200),
    principal: Principal = Depends(require_permissions("documents:read")),
    ingestion: IngestionService = Depends(get_ingestion),
) -> Page[DocumentOut]:
    rows, total = ingestion.list_documents(
        principal,
        limit=limit,
        offset=offset,
        status=status_filter,
        document_type=document_type,
        query=q,
    )
    return Page[DocumentOut](
        items=[DocumentOut.model_validate(row) for row in rows],
        meta=PageMeta(total=total, limit=limit, offset=offset, has_more=offset + len(rows) < total),
    )


@router.get(
    "/{document_id}", response_model=DocumentDetail, summary="Document detail with its latest job"
)
def get_document(
    document_id: uuid.UUID,
    principal: Principal = Depends(require_permissions("documents:read")),
    access: DocumentAccessService = Depends(get_document_access),
    session: Session = Depends(get_session),
) -> DocumentDetail:
    document = access.get_readable(principal, document_id)
    detail = DocumentDetail.model_validate(document)
    job = _latest_job(session, document.id)
    detail.job = IngestionJobOut.model_validate(job) if job else None
    return detail


@router.get(
    "/{document_id}/pages",
    response_model=list[DocumentPageOut],
    summary="Extracted text, page by page",
)
def list_pages(
    document_id: uuid.UUID,
    from_page: int = Query(default=1, ge=1),
    to_page: int | None = Query(default=None, ge=1),
    principal: Principal = Depends(require_permissions("documents:read")),
    access: DocumentAccessService = Depends(get_document_access),
    session: Session = Depends(get_session),
) -> list[DocumentPageOut]:
    document = access.get_readable(principal, document_id)
    stmt = (
        select(DocumentPage)
        .where(DocumentPage.document_id == document.id, DocumentPage.page_number >= from_page)
        .order_by(DocumentPage.page_number)
    )
    if to_page is not None:
        stmt = stmt.where(DocumentPage.page_number <= to_page)
    return [DocumentPageOut.model_validate(row) for row in session.execute(stmt).scalars()]


@router.get("/{document_id}/chunks", response_model=list[ChunkOut], summary="Chunks of a document")
def list_chunks(
    document_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require_permissions("documents:read")),
    access: DocumentAccessService = Depends(get_document_access),
    session: Session = Depends(get_session),
) -> list[ChunkOut]:
    document = access.get_readable(principal, document_id)
    stmt = (
        select(Chunk).where(Chunk.document_id == document.id).order_by(Chunk.ordinal).limit(limit)
    )
    return [ChunkOut.model_validate(row) for row in session.execute(stmt).scalars()]


@router.post(
    "/{document_id}/reprocess",
    response_model=IngestionJobOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue the document for processing again",
)
def reprocess_document(
    document_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_permissions("documents:write")),
    access: DocumentAccessService = Depends(get_document_access),
    ingestion: IngestionService = Depends(get_ingestion),
    session: Session = Depends(get_session),
) -> IngestionJobOut:
    document = access.get_readable(principal, document_id)
    job = _latest_job(session, document.id)
    if job is None:
        raise NotFoundError("This document has no processing job.")
    new_job = ingestion.retry(principal, job.id)
    request.app.state.runner.enqueue(new_job.id, session=ingestion.session)
    return IngestionJobOut.model_validate(new_job)


@router.delete(
    "/{document_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a document"
)
def delete_document(
    document_id: uuid.UUID,
    principal: Principal = Depends(require_permissions("documents:manage")),
    ingestion: IngestionService = Depends(get_ingestion),
) -> Response:
    ingestion.delete_document(principal, document_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# -- document-level permissions (Milestone 2 surface, kept here) -----------
@router.get(
    "/{document_id}/permissions",
    response_model=DocumentPermissionsOut,
    summary="Who can access this document",
)
def get_document_permissions(
    document_id: uuid.UUID,
    principal: Principal = Depends(require_permissions("documents:read")),
    access: DocumentAccessService = Depends(get_document_access),
) -> DocumentPermissionsOut:
    grants = access.list_permissions(principal, document_id)
    return DocumentPermissionsOut(
        document_id=document_id,
        restricted=bool(grants),
        grants=[DocumentPermissionOut.model_validate(grant) for grant in grants],
    )


@router.put(
    "/{document_id}/permissions",
    response_model=DocumentPermissionsOut,
    summary="Replace the access list (empty list restores the tenant default)",
)
def replace_document_permissions(
    document_id: uuid.UUID,
    payload: DocumentPermissionsUpdate,
    principal: Principal = Depends(require_permissions("documents:manage")),
    access: DocumentAccessService = Depends(get_document_access),
) -> DocumentPermissionsOut:
    entries = [(grant.subject_type, grant.subject_id, grant.permission) for grant in payload.grants]
    grants = access.replace_permissions(principal, document_id, entries)
    return DocumentPermissionsOut(
        document_id=document_id,
        restricted=bool(grants),
        grants=[DocumentPermissionOut.model_validate(grant) for grant in grants],
    )


__all__ = ["router", "DocumentPermissionLevel", "TenancyService", "Document"]
