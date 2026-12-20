"""Qdrant implementation of the vector store.

One collection holds every tenant's chunks; the tenant is a payload field and the
filter is part of the query, so a cross-tenant result is impossible by
construction rather than by filtering afterwards.
"""

from __future__ import annotations

import uuid
from typing import Any

from app.core.logging import get_logger
from app.services.vector.base import VectorHit, VectorPoint

logger = get_logger(__name__)


class QdrantVectorStore:
    def __init__(
        self, url: str, collection: str = "aegis_chunks", api_key: str | None = None
    ) -> None:
        from qdrant_client import QdrantClient

        self.collection = collection
        self._client = QdrantClient(url=url, api_key=api_key, timeout=20)

    def ensure_ready(self, dimensions: int) -> None:
        from qdrant_client.http import models as qmodels

        existing = [c.name for c in self._client.get_collections().collections]
        if self.collection in existing:
            info = self._client.get_collection(self.collection)
            size = info.config.params.vectors.size  # type: ignore[union-attr]
            if size != dimensions:
                raise RuntimeError(
                    f"Collection {self.collection} holds {size}-dimensional vectors but the "
                    f"configured model produces {dimensions}. Re-index after a model change."
                )
            return
        self._client.create_collection(
            collection_name=self.collection,
            vectors_config=qmodels.VectorParams(size=dimensions, distance=qmodels.Distance.COSINE),
        )
        # Payload indexes make the tenant filter a real index lookup, not a scan.
        for field_name in ("organization_id", "document_id"):
            self._client.create_payload_index(
                collection_name=self.collection,
                field_name=field_name,
                field_schema=qmodels.PayloadSchemaType.KEYWORD,
            )
        logger.info("qdrant_collection_created", collection=self.collection, dimensions=dimensions)

    def upsert(self, points: list[VectorPoint]) -> int:
        from qdrant_client.http import models as qmodels

        if not points:
            return 0
        self._client.upsert(
            collection_name=self.collection,
            points=[
                qmodels.PointStruct(
                    id=str(point.chunk_id),
                    vector=point.vector,
                    payload={
                        "organization_id": str(point.organization_id),
                        "document_id": str(point.document_id),
                        **point.payload,
                    },
                )
                for point in points
            ],
            wait=True,
        )
        return len(points)

    def search(
        self,
        *,
        organization_id: uuid.UUID,
        vector: list[float],
        limit: int,
        document_ids: list[uuid.UUID] | None = None,
    ) -> list[VectorHit]:
        from qdrant_client.http import models as qmodels

        conditions: list[Any] = [
            qmodels.FieldCondition(
                key="organization_id", match=qmodels.MatchValue(value=str(organization_id))
            )
        ]
        if document_ids:
            conditions.append(
                qmodels.FieldCondition(
                    key="document_id",
                    match=qmodels.MatchAny(any=[str(value) for value in document_ids]),
                )
            )
        response = self._client.query_points(
            collection_name=self.collection,
            query=vector,
            query_filter=qmodels.Filter(must=conditions),
            limit=limit,
            with_payload=True,
        )
        hits: list[VectorHit] = []
        for point in response.points:
            payload = dict(point.payload or {})
            hits.append(
                VectorHit(
                    chunk_id=uuid.UUID(str(point.id)),
                    document_id=uuid.UUID(payload["document_id"]),
                    score=float(point.score),
                    payload=payload,
                )
            )
        return hits

    def delete_document(self, organization_id: uuid.UUID, document_id: uuid.UUID) -> int:
        from qdrant_client.http import models as qmodels

        before = self.count(organization_id)
        self._client.delete(
            collection_name=self.collection,
            points_selector=qmodels.FilterSelector(
                filter=qmodels.Filter(
                    must=[
                        qmodels.FieldCondition(
                            key="organization_id",
                            match=qmodels.MatchValue(value=str(organization_id)),
                        ),
                        qmodels.FieldCondition(
                            key="document_id", match=qmodels.MatchValue(value=str(document_id))
                        ),
                    ]
                )
            ),
            wait=True,
        )
        return max(0, before - self.count(organization_id))

    def count(self, organization_id: uuid.UUID) -> int:
        from qdrant_client.http import models as qmodels

        result = self._client.count(
            collection_name=self.collection,
            count_filter=qmodels.Filter(
                must=[
                    qmodels.FieldCondition(
                        key="organization_id", match=qmodels.MatchValue(value=str(organization_id))
                    )
                ]
            ),
            exact=True,
        )
        return int(result.count)
