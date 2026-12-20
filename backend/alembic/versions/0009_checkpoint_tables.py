"""Checkpoint tables for agent runs

The LangGraph PostgreSQL checkpointer creates its own tables when ``setup()`` is called.
Doing that at runtime means a schema change happens on the first agent run, inside
whatever transaction that request is in - which is exactly where a lock or a slow DDL
statement turns into a request that never returns. The tables are created here instead,
with the same definition the library uses, and the library's own migration rows are
recorded so it never tries to create them again.

Revision ID: 0009_checkpoint_tables
Revises: 0008_agent_runs
Create Date: 2026-12-20
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0009_checkpoint_tables"
down_revision: str | None = "0008_agent_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: The checkpointer's schema, as langgraph-checkpoint-postgres 2.0.9 defines it.
TABLES = (
    """
    CREATE TABLE IF NOT EXISTS checkpoint_migrations (
        v integer NOT NULL,
        CONSTRAINT checkpoint_migrations_pkey PRIMARY KEY (v)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS checkpoints (
        thread_id text NOT NULL,
        checkpoint_ns text NOT NULL DEFAULT '',
        checkpoint_id text NOT NULL,
        parent_checkpoint_id text,
        type text,
        checkpoint jsonb NOT NULL,
        metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
        CONSTRAINT checkpoints_pkey PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS checkpoint_blobs (
        thread_id text NOT NULL,
        checkpoint_ns text NOT NULL DEFAULT '',
        channel text NOT NULL,
        version text NOT NULL,
        type text NOT NULL,
        blob bytea,
        CONSTRAINT checkpoint_blobs_pkey PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS checkpoint_writes (
        thread_id text NOT NULL,
        checkpoint_ns text NOT NULL DEFAULT '',
        checkpoint_id text NOT NULL,
        task_id text NOT NULL,
        idx integer NOT NULL,
        channel text NOT NULL,
        type text,
        blob bytea NOT NULL,
        CONSTRAINT checkpoint_writes_pkey PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
    )
    """,
    "CREATE INDEX IF NOT EXISTS checkpoints_thread_id_idx ON checkpoints (thread_id)",
    "CREATE INDEX IF NOT EXISTS checkpoint_blobs_thread_id_idx ON checkpoint_blobs (thread_id)",
    "CREATE INDEX IF NOT EXISTS checkpoint_writes_thread_id_idx ON checkpoint_writes (thread_id)",
)

#: The versions the library would have recorded had it created the schema itself.
LIBRARY_MIGRATIONS = range(0, 9)


def upgrade() -> None:
    for statement in TABLES:
        op.execute(statement)
    op.execute(
        "INSERT INTO checkpoint_migrations (v) VALUES "
        + ", ".join(f"({version})" for version in LIBRARY_MIGRATIONS)
        + " ON CONFLICT (v) DO NOTHING"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS checkpoint_writes")
    op.execute("DROP TABLE IF EXISTS checkpoint_blobs")
    op.execute("DROP TABLE IF EXISTS checkpoints")
    op.execute("DROP TABLE IF EXISTS checkpoint_migrations")
