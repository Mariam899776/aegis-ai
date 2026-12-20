"""Request and response models for agent runs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class RunIn(BaseModel):
    question: str = Field(
        min_length=3, max_length=2000, examples=["What is the late delivery penalty?"]
    )
    conversation_id: uuid.UUID | None = None


class ResumeIn(BaseModel):
    approved: bool
    note: str | None = Field(default=None, max_length=500)


class StepOut(BaseModel):
    node: str
    decision: str
    duration_ms: float
    detail: dict[str, Any] = Field(default_factory=dict)


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question: str
    status: str
    intent: str | None
    retries: int
    latency_ms: float | None
    abstention_reason: str | None
    answer_text: str | None
    claims: list[dict[str, Any]]
    plan: list[dict[str, Any]]
    risk: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class RunDetail(RunOut):
    trace: list[StepOut]
    error: str | None = None
