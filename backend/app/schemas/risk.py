"""Risk register request and response models."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class EvidenceOut(BaseModel):
    document_id: str | None
    document_title: str
    page: int | None
    quote: str


class RiskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    category: str
    nature: str
    code: str
    subject: str | None
    title: str
    severity: int
    likelihood: int
    score: int
    band: str
    rationale: str
    evidence: list[EvidenceOut]
    status: str
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    review_note: str | None
    first_seen_at: datetime | None
    last_seen_at: datetime | None


class BuildOut(BaseModel):
    items: int
    risks: int
    coverage: int
    created: int
    updated: int
    bands: dict[str, int]
    documents: int
    documents_without_facts: int
    skipped: list[dict[str, Any]]


class ReviewIn(BaseModel):
    action: str = Field(examples=["start_review", "accept", "dismiss", "mitigate", "reopen"])
    note: str | None = Field(default=None, max_length=2000)
