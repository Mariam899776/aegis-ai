"""Separate coverage warnings from risks in the register

Milestone 9 review: three of the eight rules scored the presence of a document rather
than a risk. They were rewritten to score something that could hurt, and the one rule
that is genuinely about the register's own blind spots - a document that produced no
facts - is kept but marked ``nature="coverage"`` so it is read apart from the risks.
Existing rows default to ``risk``.

Revision ID: 0011_risk_item_nature
Revises: 0010_risk_items
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "0011_risk_item_nature"
down_revision: str | None = "0010_risk_items"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "risk_items",
        sa.Column("nature", sa.String(length=20), nullable=False, server_default="risk"),
    )
    op.create_index(op.f("ix_risk_items_nature"), "risk_items", ["nature"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_risk_items_nature"), table_name="risk_items")
    op.drop_column("risk_items", "nature")
