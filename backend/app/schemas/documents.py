"""Document and ingestion models."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.db.models.enums import (
    DocumentPermissionLevel,
    DocumentStatus,
    DocumentType,
    IngestionStage,
    IngestionStatus,
    SubjectType,
)


class DocumentPermissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject_type: SubjectType
    subject_id: uuid.UUID
    permission: DocumentPermissionLevel


class DocumentPermissionGrant(BaseModel):
    subject_type: SubjectType
    subject_id: uuid.UUID
    permission: DocumentPermissionLevel = DocumentPermissionLevel.READ


class DocumentPermissionsUpdate(BaseModel):
    grants: list[DocumentPermissionGrant] = Field(
        default_factory=list,
        description=(
            "Replaces the document's access list. An empty list restores the tenant default."
        ),
    )


class DocumentPermissionsOut(BaseModel):
    document_id: uuid.UUID
    restricted: bool = Field(description="True when the document has an explicit access list.")
    grants: list[DocumentPermissionOut]


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    title: str | None = None
    content_type: str
    byte_size: int
    sha256: str
    document_type: DocumentType
    status: DocumentStatus
    page_count: int | None = None
    version: int
    created_at: datetime
    updated_at: datetime


class DocumentDetail(DocumentOut):
    extra: dict[str, Any] = Field(default_factory=dict)
    job: IngestionJobOut | None = None


class DocumentPageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    page_number: int
    label: str | None = None
    text: str
    char_count: int
    is_scanned: bool
    ocr_applied: bool


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ordinal: int
    strategy: str
    content: str
    token_count: int
    page_from: int
    page_to: int
    section_path: list[str]


class IngestionJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    status: IngestionStatus
    stage: IngestionStage
    attempt: int
    error_code: str | None = None
    error_detail: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime


class UploadResponse(BaseModel):
    document: DocumentOut
    job: IngestionJobOut


DocumentDetail.model_rebuild()
