"""Chat, citation and evidence shapes."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", max_length=300)


class ConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    message_count: int = 0


class ClaimOut(BaseModel):
    id: uuid.UUID
    ordinal: int
    text: str
    quote: str
    document_id: uuid.UUID
    chunk_id: uuid.UUID
    page: int
    page_to: int
    section_path: list[str]
    score: float
    validated: bool
    invalid_reason: str | None


class MessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    status: str
    abstention_reason: str | None
    retrieval: dict
    created_at: datetime
    claims: list[ClaimOut] = Field(default_factory=list)


class ConversationDetail(ConversationOut):
    messages: list[MessageOut] = Field(default_factory=list)


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=2000)


class EvidenceOut(BaseModel):
    claim_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    page: int
    page_to: int
    section_path: list[str]
    quote: str
    #: Character offsets of the quote in ``page_text``, so a viewer can highlight it.
    start: int
    end: int
    page_text: str
    chunk_text: str
    validated: bool
    invalid_reason: str | None
