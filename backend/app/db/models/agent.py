"""Stored agent runs: the trace, the decision and the answer.

A run is a row because the acceptance criterion for this milestone is that every
run is reproducible from its trace. The trace is the list of nodes with their
decisions and timings; the checkpoint lives in the LangGraph tables, keyed by the
thread id stored here.
"""

from __future__ import annotations

import uuid

from sqlalchemy import Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TenantScopedMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models.enums import AgentRunStatus, pg_enum


class AgentRun(Base, UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin):
    __tablename__ = "agent_runs"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[AgentRunStatus] = mapped_column(
        pg_enum(AgentRunStatus, "agent_run_status"),
        nullable=False,
        default=AgentRunStatus.RUNNING,
    )
    intent: Mapped[str | None] = mapped_column(String(40), nullable=True)
    retries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    abstention_reason: Mapped[str | None] = mapped_column(String(60), nullable=True)
    answer_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    claims: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    trace: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    plan: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    risk: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    thread_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
