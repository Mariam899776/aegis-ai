"""In-memory vector store for tests that must not need a server.

It implements the same contract and the same tenant filter, so a test can assert
store behaviour without Qdrant running.
"""

from __future__ import annotations

import uuid

from app.services.vector.base import VectorHit, VectorPoint


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(y * y for y in b) ** 0.5
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


class MemoryVectorStore:
    def __init__(self) -> None:
        self._points: dict[uuid.UUID, VectorPoint] = {}
        self._dimensions: int | None = None

    def ensure_ready(self, dimensions: int) -> None:
        if self._dimensions is not None and self._dimensions != dimensions:
            raise RuntimeError("dimension mismatch")
        self._dimensions = dimensions

    def upsert(self, points: list[VectorPoint]) -> int:
        for point in points:
            self._points[point.chunk_id] = point
        return len(points)

    def search(
        self,
        *,
        organization_id: uuid.UUID,
        vector: list[float],
        limit: int,
        document_ids: list[uuid.UUID] | None = None,
    ) -> list[VectorHit]:
        candidates = [
            point
            for point in self._points.values()
            if point.organization_id == organization_id
            and (document_ids is None or point.document_id in document_ids)
        ]
        scored = sorted(
            (
                VectorHit(
                    chunk_id=point.chunk_id,
                    document_id=point.document_id,
                    score=_cosine(vector, point.vector),
                    payload=point.payload,
                )
                for point in candidates
            ),
            key=lambda hit: hit.score,
            reverse=True,
        )
        return scored[:limit]

    def delete_document(self, organization_id: uuid.UUID, document_id: uuid.UUID) -> int:
        doomed = [
            chunk_id
            for chunk_id, point in self._points.items()
            if point.organization_id == organization_id and point.document_id == document_id
        ]
        for chunk_id in doomed:
            del self._points[chunk_id]
        return len(doomed)

    def count(self, organization_id: uuid.UUID) -> int:
        return sum(1 for point in self._points.values() if point.organization_id == organization_id)
