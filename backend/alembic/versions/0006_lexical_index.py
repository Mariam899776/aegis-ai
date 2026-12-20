"""A lexical index that can hold Arabic as well as English

``chunks.search_text`` holds a lowercased, Arabic-normalised copy of the content and
``chunks.content_tsv_simple`` is a stored generated tsvector over it, so the sparse
retriever can search Arabic without a language configuration PostgreSQL does not
ship. The English index from migration 0004 stays: it stems, which the simple
configuration does not.

Revision ID: 0006_lexical_index
Revises: 0005_conversations
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_lexical_index"
down_revision: str | None = "0005_conversations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("chunks", sa.Column("search_text", sa.Text(), nullable=True))
    op.add_column(
        "chunks",
        sa.Column(
            "content_tsv_simple",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('simple', coalesce(search_text, content))", persisted=True),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_chunks_content_tsv_simple", "chunks", ["content_tsv_simple"], postgresql_using="gin"
    )


def downgrade() -> None:
    op.drop_index("ix_chunks_content_tsv_simple", table_name="chunks")
    op.drop_column("chunks", "content_tsv_simple")
    op.drop_column("chunks", "search_text")
