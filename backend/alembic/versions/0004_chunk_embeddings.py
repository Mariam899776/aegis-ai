"""Chunk embeddings, the demo-mode vector store and the lexical index

In full deployment mode vectors live in Qdrant and ``chunk_embeddings`` stays
empty. In demo mode this table is the store: cosine similarity is computed in SQL
over a double precision array, which needs no extension and no second server.

pgvector is deliberately not required. The extension is not present in the
PostgreSQL build this project runs on, and a migration that fails on a missing
extension would break the one-command start. When pgvector is available the
column becomes ``vector(384)`` with an HNSW index and only
``app/services/vector/postgres_store.py`` changes, because retrieval goes through
an interface rather than the table.

``chunks.content_tsv`` is a stored generated column, so the lexical index is
always in step with the text and is written in the same transaction as the chunk
itself. Hybrid retrieval in Milestone 6 reads it.

Revision ID: 0004_chunk_embeddings
Revises: 0003_ingestion
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_chunk_embeddings"
down_revision: str | None = "0003_ingestion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chunk_embeddings",
        sa.Column("chunk_id", sa.UUID(), nullable=False),
        sa.Column("document_id", sa.UUID(), nullable=False),
        sa.Column("model_id", sa.String(length=200), nullable=False),
        sa.Column("model_revision", sa.String(length=80), nullable=True),
        sa.Column("dimensions", sa.Integer(), nullable=False),
        sa.Column("embedding", postgresql.ARRAY(sa.Float()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["chunk_id"],
            ["chunks.id"],
            name=op.f("fk_chunk_embeddings_chunk_id_chunks"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_chunk_embeddings_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_chunk_embeddings_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("chunk_id", name=op.f("pk_chunk_embeddings")),
    )
    op.create_index(
        "ix_chunk_embeddings_org_document",
        "chunk_embeddings",
        ["organization_id", "document_id"],
    )
    op.create_index(
        "ix_chunk_embeddings_org_model",
        "chunk_embeddings",
        ["organization_id", "model_id"],
    )

    op.create_index(
        "ix_chunk_embeddings_organization_id", "chunk_embeddings", ["organization_id"]
    )

    # Lexical index: a stored generated column cannot drift from the content.
    op.add_column(
        "chunks",
        sa.Column(
            "content_tsv",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('english', content)", persisted=True),
            nullable=True,
        ),
    )
    op.create_index("ix_chunks_content_tsv", "chunks", ["content_tsv"], postgresql_using="gin")


def downgrade() -> None:
    op.drop_index("ix_chunks_content_tsv", table_name="chunks")
    op.drop_column("chunks", "content_tsv")
    op.drop_index("ix_chunk_embeddings_org_model", table_name="chunk_embeddings")
    op.drop_index("ix_chunk_embeddings_organization_id", table_name="chunk_embeddings")
    op.drop_index("ix_chunk_embeddings_org_document", table_name="chunk_embeddings")
    op.drop_table("chunk_embeddings")
