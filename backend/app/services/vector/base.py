"""Vector store contract.

Two implementations ship with Milestone 4:

* :class:`~app.services.vector.qdrant_store.QdrantVectorStore` - the full-stack
  path, with payload filters so tenant and permission constraints are applied
  inside the search rather than to its results.
* :class:`~app.services.vector.postgres_store.PostgresVectorStore` - the demo
  path, which keeps vectors in PostgreSQL. It uses a plain array column and a
  cosine scan today; the pgvector column and HNSW index are a drop-in change once
  the extension is available, which is why the interface does not leak either
  choice.

A filter is always applied by the store, never by the caller afterwards: a
restricted vector must never occupy a result slot.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class VectorPoint:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    organization_id: uuid.UUID
    vector: list[float]
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class VectorHit:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    score: float
    payload: dict[str, Any] = field(default_factory=dict)


class VectorStore(Protocol):
    def ensure_ready(self, dimensions: int) -> None:
        """Create the collection or table for this model's dimensions."""

    def upsert(self, points: list[VectorPoint]) -> int:
        """Insert or replace points. Returns the number written."""

    def search(
        self,
        *,
        organization_id: uuid.UUID,
        vector: list[float],
        limit: int,
        document_ids: list[uuid.UUID] | None = None,
    ) -> list[VectorHit]:
        """Nearest neighbours inside one organization."""

    def delete_document(self, organization_id: uuid.UUID, document_id: uuid.UUID) -> int:
        """Remove every vector belonging to a document."""

    def count(self, organization_id: uuid.UUID) -> int:
        """Vectors stored for one organization."""
