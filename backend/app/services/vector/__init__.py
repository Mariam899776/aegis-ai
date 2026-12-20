"""Vector store selection.

Full deployment uses Qdrant; demo mode keeps vectors in PostgreSQL. The choice is
made once, here, so services receive a store and never branch on the mode.
"""

from __future__ import annotations

from app.core.config import Settings, VectorBackend
from app.services.vector.base import VectorHit, VectorPoint, VectorStore


def _model_slug(model_name: str) -> str:
    """A collection per model: vectors from two models are not comparable."""
    return "".join(char if char.isalnum() else "_" for char in model_name.lower())


def build_vector_store(settings: Settings, session: object | None = None) -> VectorStore:
    if settings.vector_backend is VectorBackend.PGVECTOR:
        from app.services.vector.postgres_store import PostgresVectorStore

        if session is None:
            raise ValueError("The PostgreSQL vector store needs a session")
        return PostgresVectorStore(
            session,  # type: ignore[arg-type]
            settings.embedding_model,
            model_revision=settings.embedding_revision,
        )

    from app.services.vector.qdrant_store import QdrantVectorStore

    return QdrantVectorStore(
        url=settings.qdrant.url,
        collection=f"{settings.qdrant.collection_prefix}_chunks_{_model_slug(settings.embedding_model)}",
        api_key=settings.qdrant.api_key.get_secret_value() if settings.qdrant.api_key else None,
    )


__all__ = ["VectorHit", "VectorPoint", "VectorStore", "build_vector_store"]
