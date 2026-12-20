"""Entities, aliases and evidence-backed relationships.

Three rules the schema enforces rather than documents:

1. **No relationship without a chunk.** ``relationships.source_chunk_id`` is NOT
   NULL and cascades from ``chunks``, so an edge whose evidence is deleted cannot
   survive it. A relationship is a claim about documents, and it carries the
   passage that makes it.
2. **Merges are reversible.** An alias merge sets ``merged_into_id`` on the entity
   that lost; nothing is deleted and nothing is rewritten, so unmerging restores
   the previous state exactly.
3. **Everything is tenant-scoped.** Traversal filters on the organization and on
   document permissions, in the query rather than after it.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TenantScopedMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Entity(Base, UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin):
    __tablename__ = "entities"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "kind", "normalized_name", name="uq_entities_org_kind_name"
        ),
        Index("ix_entities_org_kind", "organization_id", "kind"),
    )

    #: organization | equipment | incident | document_reference | amount
    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    #: Case-folded, punctuation-stripped, Arabic-normalised name used for matching.
    normalized_name: Mapped[str] = mapped_column(String(300), nullable=False)
    #: Set when this entity was merged into another. Reversible: unmerging clears it.
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("entities.id", ondelete="SET NULL"), nullable=True
    )
    merged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("chunks.id", ondelete="SET NULL"), nullable=True
    )

    aliases: Mapped[list[EntityAlias]] = relationship(
        back_populates="entity", cascade="all, delete-orphan"
    )


class EntityAlias(Base, UUIDPrimaryKeyMixin, TenantScopedMixin):
    __tablename__ = "entity_aliases"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "entity_id", "alias", name="uq_entity_aliases_entity_alias"
        ),
    )

    entity_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("entities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    alias: Mapped[str] = mapped_column(String(300), nullable=False)
    normalized_alias: Mapped[str] = mapped_column(String(300), nullable=False)
    source_chunk_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("chunks.id", ondelete="SET NULL"), nullable=True
    )

    entity: Mapped[Entity] = relationship(back_populates="aliases")


class Relationship(Base, UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin):
    __tablename__ = "relationships"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "subject_id",
            "predicate",
            "object_id",
            "source_chunk_id",
            name="uq_relationships_edge",
        ),
        Index("ix_relationships_org_subject", "organization_id", "subject_id"),
        Index("ix_relationships_org_object", "organization_id", "object_id"),
    )

    subject_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("entities.id", ondelete="CASCADE"), nullable=False
    )
    predicate: Mapped[str] = mapped_column(String(60), nullable=False)
    object_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("entities.id", ondelete="CASCADE"), nullable=False
    )
    confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.5)
    #: The passage that supports the edge. NOT NULL on purpose.
    source_chunk_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("chunks.id", ondelete="CASCADE"), nullable=False
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    page: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    #: The sentence the relationship was read from, stored so a UI can show it.
    quote: Mapped[str] = mapped_column(Text, nullable=False, default="")
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, nullable=False, default=dict)
