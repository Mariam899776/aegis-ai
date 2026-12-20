"""Extracted content and the ingestion pipeline's state.

Three tables:

* ``document_pages`` - the text of each page or sheet, exactly as parsed, with the
  character range it occupied in the document. This is what makes a citation's
  page number verifiable: a page is a row, not a guess.
* ``chunks`` - the baseline retrieval unit produced at the end of ingestion.
  Milestone 4 adds the advanced strategies; this table is the shape they fill.
* ``ingestion_jobs`` - one row per processing attempt, carrying the stage it
  reached, the error it hit and the timings, so a failure is visible rather than
  a document that silently stays "processing".
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TenantScopedMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models.enums import IngestionStage, IngestionStatus, pg_enum

if TYPE_CHECKING:
    from app.db.models.document import Document


class DocumentPage(Base, UUIDPrimaryKeyMixin, TenantScopedMixin):
    __tablename__ = "document_pages"
    __table_args__ = (
        UniqueConstraint(
            "document_id", "page_number", name="uq_document_pages_document_id_page_number"
        ),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    char_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_scanned: Mapped[bool] = mapped_column(default=False, nullable=False)
    ocr_applied: Mapped[bool] = mapped_column(default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    document: Mapped[Document] = relationship(back_populates="pages")  # noqa: F821


class Chunk(Base, UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin):
    __tablename__ = "chunks"
    __table_args__ = (
        Index("ix_chunks_document_id_ordinal", "document_id", "ordinal"),
        Index("ix_chunks_content_tsv", "content_tsv", postgresql_using="gin"),
        Index("ix_chunks_content_tsv_simple", "content_tsv_simple", postgresql_using="gin"),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    strategy: Mapped[str] = mapped_column(String(40), nullable=False, default="page_paragraph")
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    page_from: Mapped[int] = mapped_column(Integer, nullable=False)
    page_to: Mapped[int] = mapped_column(Integer, nullable=False)
    section_path: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    #: Lowercased, Arabic-normalised copy of the content, written by the pipeline.
    #: The lexical index is built from this rather than from ``content`` so that
    #: Arabic spelling variants and case cannot make one word into two tokens.
    search_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Stored generated columns: PostgreSQL keeps the lexical indexes in step with
    # the text, so they cannot drift and need no trigger.
    content_tsv: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', content)", persisted=True),
        nullable=True,
    )
    content_tsv_simple: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('simple', coalesce(search_text, content))", persisted=True),
        nullable=True,
    )

    document: Mapped[Document] = relationship(back_populates="chunks")  # noqa: F821


class IngestionJob(Base, UUIDPrimaryKeyMixin, TenantScopedMixin):
    __tablename__ = "ingestion_jobs"
    __table_args__ = (
        Index("ix_ingestion_jobs_organization_id_created_at", "organization_id", "created_at"),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[IngestionStatus] = mapped_column(
        pg_enum(IngestionStatus, "ingestion_status"),
        nullable=False,
        default=IngestionStatus.QUEUED,
    )
    stage: Mapped[IngestionStage] = mapped_column(
        pg_enum(IngestionStage, "ingestion_stage"),
        nullable=False,
        default=IngestionStage.QUEUED,
    )
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    error_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(String(600), nullable=True)
    metrics: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    document: Mapped[Document] = relationship(back_populates="jobs")  # noqa: F821
