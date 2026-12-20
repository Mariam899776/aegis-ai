"""Stored vectors.

In full mode vectors live in Qdrant and this table stays empty; in demo mode it
is the vector store. The column is a plain ``double precision[]`` rather than
pgvector's ``vector`` type so the schema applies to any PostgreSQL without the
extension. When pgvector is present the column and index are swapped by a
migration and nothing above this layer changes.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TenantScopedMixin


class ChunkEmbedding(Base, TenantScopedMixin):
    __tablename__ = "chunk_embeddings"
    __table_args__ = (
        Index("ix_chunk_embeddings_org_document", "organization_id", "document_id"),
        Index("ix_chunk_embeddings_org_model", "organization_id", "model_id"),
    )

    chunk_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("chunks.id", ondelete="CASCADE"),
        primary_key=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    model_revision: Mapped[str | None] = mapped_column(String(80), nullable=True)
    model_id: Mapped[str] = mapped_column(String(200), nullable=False)
    dimensions: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(ARRAY(Float), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
