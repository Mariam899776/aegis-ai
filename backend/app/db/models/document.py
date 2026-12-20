"""Documents and document-level permissions.

The documents table lands in Milestone 2 rather than Milestone 3: document-level
permissions are an authorization concern, and a permission table with nothing to
point at could not be enforced or tested. Ingestion, parsing and chunking are
still Milestone 3; what exists here is the record an uploaded document becomes.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TenantScopedMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models.enums import (
    DocumentPermissionLevel,
    DocumentStatus,
    DocumentType,
    SubjectType,
    pg_enum,
)

if TYPE_CHECKING:
    from app.db.models.ingestion import Chunk, DocumentPage, IngestionJob


class Document(Base, UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("organization_id", "sha256", name="uq_documents_organization_id_sha256"),
    )

    filename: Mapped[str] = mapped_column(String(400), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    document_type: Mapped[DocumentType] = mapped_column(
        pg_enum(DocumentType, "document_type"), nullable=False, default=DocumentType.OTHER
    )
    status: Mapped[DocumentStatus] = mapped_column(
        pg_enum(DocumentStatus, "document_status"),
        nullable=False,
        default=DocumentStatus.UPLOADED,
    )
    title: Mapped[str | None] = mapped_column(String(400), nullable=True)
    language: Mapped[str | None] = mapped_column(String(16), nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    storage_key: Mapped[str | None] = mapped_column(String(600), nullable=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extra: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    permissions: Mapped[list[DocumentPermission]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )
    pages: Mapped[list[DocumentPage]] = relationship(  # noqa: F821
        back_populates="document", cascade="all, delete-orphan"
    )
    chunks: Mapped[list[Chunk]] = relationship(  # noqa: F821
        back_populates="document", cascade="all, delete-orphan"
    )
    jobs: Mapped[list[IngestionJob]] = relationship(  # noqa: F821
        back_populates="document", cascade="all, delete-orphan"
    )


class DocumentPermission(Base, UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin):
    """An explicit grant on one document.

    A document with no rows here inherits the tenant default (any member holding
    ``documents:read``). Once a row exists the document is restricted to the
    subjects listed, which is why adding the first grant is an audited action.
    """

    __tablename__ = "document_permissions"
    __table_args__ = (
        UniqueConstraint(
            "document_id",
            "subject_type",
            "subject_id",
            name="uq_document_permissions_document_id_subject_type_subject_id",
        ),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    subject_type: Mapped[SubjectType] = mapped_column(
        pg_enum(SubjectType, "subject_type"), nullable=False
    )
    subject_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False, index=True)
    permission: Mapped[DocumentPermissionLevel] = mapped_column(
        pg_enum(DocumentPermissionLevel, "document_permission_level"),
        nullable=False,
        default=DocumentPermissionLevel.READ,
    )
    granted_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    document: Mapped[Document] = relationship(back_populates="permissions")
