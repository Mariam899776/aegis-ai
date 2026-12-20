"""Retrieval request and response shapes."""

from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class RetrievalConfigOut(BaseModel):
    chunk_strategy: str
    chunk_size_tokens: int
    chunk_overlap_tokens: int
    chars_per_token: int
    embedding_model: str
    embedding_revision: str | None
    embedding_dimensions: int | None
    vector_store: str
    mode: str = "hybrid_rerank"
    rerank_model: str = ""
    top_k: int
    min_score: float
    strategies: list[str]


class RetrievalSearchIn(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    top_k: int = Field(default=10, ge=1, le=50)
    document_ids: list[uuid.UUID] | None = None
    min_score: float | None = Field(default=None, ge=0.0, le=1.0)
    #: dense | hybrid | hybrid_rerank. Omit to use the configured default.
    mode: str | None = Field(default=None, pattern="^(dense|hybrid|hybrid_rerank)$")


class RetrievedChunkOut(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    page_from: int
    page_to: int
    score: float
    content: str
    section_path: list[str]
    strategy: str
    is_parent: bool
    dense_rank: int | None = None
    sparse_rank: int | None = None
    fused_score: float | None = None
    rerank_score: float | None = None


class RetrievalSearchOut(BaseModel):
    query: str
    answerable: bool
    reason: str | None
    top_score: float | None
    chunks: list[RetrievedChunkOut]
    strategy: str
    embedding_model: str
    duration_ms: float
    candidates: int
    mode: str = "dense"
    sparse_candidates: int = 0
    reranked: bool = False
