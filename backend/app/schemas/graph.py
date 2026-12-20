"""Knowledge graph shapes."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class EntityOut(BaseModel):
    id: uuid.UUID
    kind: str
    name: str
    merged_into_id: uuid.UUID | None = None


class EdgeOut(BaseModel):
    id: uuid.UUID
    predicate: str
    subject: EntityOut
    object: EntityOut
    document_id: uuid.UUID
    document_title: str
    chunk_id: uuid.UUID
    page: int
    quote: str
    confidence: float


class TraversalOut(BaseModel):
    root: EntityOut
    nodes: list[EntityOut]
    edges: list[EdgeOut]
    depth_reached: int
    truncated: bool


class MergeIn(BaseModel):
    target_id: uuid.UUID


class AliasIn(BaseModel):
    alias: str = Field(min_length=2, max_length=300)
