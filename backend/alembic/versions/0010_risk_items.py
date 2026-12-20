"""Risk register rows

One row per (category, code, subject) in an organization, upserted when the register is
recomputed so that a review survives a rebuild. The status enum is created explicitly for
the same reason as migration 0008: it outlives the table, and a re-applied migration must
not fail on a type that already exists.

Revision ID: 0010_risk_items
Revises: 0009_checkpoint_tables
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0010_risk_items"
down_revision: str | None = "0009_checkpoint_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RISK_STATUS = postgresql.ENUM(
    "open",
    "reviewing",
    "accepted",
    "mitigated",
    "dismissed",
    name="risk_status",
    create_type=False,
)


def upgrade() -> None:
    op.execute(
        "DO $$ BEGIN CREATE TYPE risk_status AS ENUM "
        "('open', 'reviewing', 'accepted', 'mitigated', 'dismissed'); "
        "EXCEPTION WHEN duplicate_object THEN NULL; END $$;"
    )
    op.create_table(
        "risk_items",
        sa.Column("key", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("code", sa.String(length=60), nullable=False),
        sa.Column("subject", sa.String(length=300), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("severity", sa.Integer(), nullable=False),
        sa.Column("likelihood", sa.Integer(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("band", sa.String(length=20), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("status", RISK_STATUS, nullable=False),
        sa.Column("reviewed_by", sa.UUID(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_risk_items_organization_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name=op.f("fk_risk_items_reviewed_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_risk_items")),
        sa.UniqueConstraint("organization_id", "key", name="uq_risk_items_organization_id_key"),
    )
    op.create_index(op.f("ix_risk_items_band"), "risk_items", ["band"], unique=False)
    op.create_index(op.f("ix_risk_items_category"), "risk_items", ["category"], unique=False)
    op.create_index(
        op.f("ix_risk_items_organization_id"), "risk_items", ["organization_id"], unique=False
    )
    op.create_index(op.f("ix_risk_items_score"), "risk_items", ["score"], unique=False)
    op.create_index(op.f("ix_risk_items_status"), "risk_items", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_risk_items_status"), table_name="risk_items")
    op.drop_index(op.f("ix_risk_items_score"), table_name="risk_items")
    op.drop_index(op.f("ix_risk_items_organization_id"), table_name="risk_items")
    op.drop_index(op.f("ix_risk_items_category"), table_name="risk_items")
    op.drop_index(op.f("ix_risk_items_band"), table_name="risk_items")
    op.drop_table("risk_items")
    op.execute("DROP TYPE IF EXISTS risk_status")
