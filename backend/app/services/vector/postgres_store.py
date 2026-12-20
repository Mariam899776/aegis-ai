"""PostgreSQL implementation of the vector store (demo mode).

Cosine similarity is computed in SQL over an array column. At demo scale - tens of
thousands of chunks - that is fast enough to be honest about, and it needs no
extension, no second server and no card. The tenant filter is part of the query.

When the pgvector extension is available, the column becomes ``vector(384)`` with
an HNSW index and this file's query is replaced by an ``<=>`` operator; the
interface above it does not change, which is the point of having the interface.
"""

from __future__ import annotations

import uuid

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.db.models import ChunkEmbedding
from app.services.vector.base import VectorHit, VectorPoint

SEARCH_SQL = text(
    """
    SELECT chunk_id,
           document_id,
           (
             SELECT sum(a * b)
             FROM unnest(embedding, CAST(:query AS double precision[])) AS t(a, b)
           ) / (
             sqrt((SELECT sum(a * a) FROM unnest(embedding) AS a))
             * CAST(:query_norm AS double precision)
           ) AS score
    FROM chunk_embeddings
    WHERE organization_id = CAST(:organization_id AS uuid)
      AND model_id = :model_id
    ORDER BY score DESC
    LIMIT CAST(:limit AS integer)
    """
)

SEARCH_SQL_SCOPED = text(
    """
    SELECT chunk_id,
           document_id,
           (
             SELECT sum(a * b)
             FROM unnest(embedding, CAST(:query AS double precision[])) AS t(a, b)
           ) / (
             sqrt((SELECT sum(a * a) FROM unnest(embedding) AS a))
             * CAST(:query_norm AS double precision)
           ) AS score
    FROM chunk_embeddings
    WHERE organization_id = CAST(:organization_id AS uuid)
      AND model_id = :model_id
      AND document_id = ANY(CAST(:document_ids AS uuid[]))
    ORDER BY score DESC
    LIMIT CAST(:limit AS integer)
    """
)


class PostgresVectorStore:
    def __init__(self, session: Session, model_id: str, model_revision: str | None = None) -> None:
        self.session = session
        self.model_id = model_id
        self.model_revision = model_revision

    def ensure_ready(self, dimensions: int) -> None:
        """Nothing to create: the table is part of the schema."""
        return None

    def upsert(self, points: list[VectorPoint]) -> int:
        if not points:
            return 0
        ids = [point.chunk_id for point in points]
        self.session.execute(delete(ChunkEmbedding).where(ChunkEmbedding.chunk_id.in_(ids)))
        self.session.add_all(
            [
                ChunkEmbedding(
                    chunk_id=point.chunk_id,
                    document_id=point.document_id,
                    organization_id=point.organization_id,
                    model_id=self.model_id,
                    model_revision=self.model_revision,
                    dimensions=len(point.vector),
                    embedding=point.vector,
                )
                for point in points
            ]
        )
        self.session.flush()
        return len(points)

    def search(
        self,
        *,
        organization_id: uuid.UUID,
        vector: list[float],
        limit: int,
        document_ids: list[uuid.UUID] | None = None,
    ) -> list[VectorHit]:
        norm = sum(value * value for value in vector) ** 0.5 or 1.0
        statement = SEARCH_SQL_SCOPED if document_ids else SEARCH_SQL
        parameters: dict[str, object] = {
            "query": vector,
            "query_norm": norm,
            "organization_id": str(organization_id),
            "model_id": self.model_id,
            "limit": limit,
        }
        if document_ids:
            parameters["document_ids"] = [str(document_id) for document_id in document_ids]
        rows = self.session.execute(statement, parameters).all()
        return [
            VectorHit(
                chunk_id=row.chunk_id,
                document_id=row.document_id,
                score=float(row.score or 0.0),
            )
            for row in rows
        ]

    def delete_document(self, organization_id: uuid.UUID, document_id: uuid.UUID) -> int:
        result = self.session.execute(
            delete(ChunkEmbedding).where(
                ChunkEmbedding.organization_id == organization_id,
                ChunkEmbedding.document_id == document_id,
            )
        )
        return int(result.rowcount or 0)

    def count(self, organization_id: uuid.UUID) -> int:
        return int(
            self.session.execute(
                select(func.count())
                .select_from(ChunkEmbedding)
                .where(ChunkEmbedding.organization_id == organization_id)
            ).scalar_one()
        )
