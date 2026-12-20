"""Baseline: migration chain start.

Domain tables arrive with Milestone 2 (authentication and database
infrastructure). This revision exists so that ``alembic upgrade head`` works on
a fresh database from day one and so that the chain has a stable root.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

revision: str = "0001_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
