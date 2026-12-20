"""Retrieval over the chunk index.

Three rules hold here and are asserted by tests:

* the tenant filter is inside the vector query, not applied to its results;
* document-level permissions are resolved to a set of readable document ids and
  passed to the store as a filter, so a restricted chunk cannot take a slot that
  an allowed chunk would have had;
* a search that finds nothing usable says so instead of returning the nearest
  thing anyway. ``answerable`` is false when the best score is under the
  configured floor, and the caller is expected to abstain rather than guess.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Chunk, Document
from app.db.models.enums import DocumentPermissionLevel
from app.db.repositories.documents import DocumentRepository
from app.services.embeddings.service import EmbeddingService
from app.services.tenancy.documents import DocumentAccessService
from app.services.tenancy.service import Principal
from app.services.vector import VectorStore, build_vector_store


@dataclass
class RetrievedChunk:
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    page_from: int
    page_to: int
    score: float
    content: str
    section_path: list[str] = field(default_factory=list)
    strategy: str = ""
    is_parent: bool = False


@dataclass
class SearchResult:
    query: str
    chunks: list[RetrievedChunk]
    answerable: bool
    reason: str | None
    top_score: float | None
    strategy: str
    embedding_model: str
    duration_ms: float
    candidates: int


class RetrievalService:
    def __init__(
        self,
        session: Session,
        settings: Settings,
        embedder: EmbeddingService | None = None,
        vector_store: VectorStore | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.documents = DocumentRepository(session)
        self.access = DocumentAccessService(session)
        self._embedder = embedder
        self._vector_store = vector_store

    @property
    def embedder(self) -> EmbeddingService:
        if self._embedder is None:
            from app.services.embeddings.service import get_embedding_service

            self._embedder = get_embedding_service(
                self.settings.embedding_model, self.settings.embedding_revision
            )
        return self._embedder

    @property
    def vector_store(self) -> VectorStore:
        if self._vector_store is None:
            self._vector_store = build_vector_store(self.settings, self.session)
        return self._vector_store

    # -- configuration -------------------------------------------------------

    def config(self) -> dict[str, Any]:
        dimensions = EmbeddingService.known_dimensions(self.settings.embedding_model)
        if dimensions is None:
            try:
                dimensions = self.embedder.dimensions
            except Exception:  # noqa: BLE001 - reporting config must not fail on a model
                dimensions = None
        return {
            "chunk_strategy": self.settings.chunk_strategy,
            "chunk_size_tokens": self.settings.chunk_size_tokens,
            "chunk_overlap_tokens": self.settings.chunk_overlap_tokens,
            "chars_per_token": self.settings.chars_per_token,
            "embedding_model": self.settings.embedding_model,
            "embedding_revision": self.settings.embedding_revision,
            "embedding_dimensions": dimensions,
            "vector_store": self.settings.deployment_mode.value,
            "top_k": self.settings.retrieval_top_k_dense,
            "min_score": self.settings.retrieval_min_score,
            "strategies": sorted(
                ["fixed_overlap", "recursive", "structure_aware", "table_aware", "semantic"]
            ),
        }

    # -- search --------------------------------------------------------------

    def readable_document_ids(
        self, principal: Principal, document_ids: list[uuid.UUID] | None
    ) -> list[uuid.UUID]:
        """Documents this principal may read, resolved in SQL by tenant first."""
        return self.documents.readable_ids(
            principal.organization_id,
            principal.user_id,
            principal.role_id,
            unrestricted=principal.can("documents:manage"),
            document_ids=document_ids,
        )

    def search(
        self,
        principal: Principal,
        query: str,
        *,
        top_k: int | None = None,
        document_ids: list[uuid.UUID] | None = None,
        min_score: float | None = None,
    ) -> SearchResult:
        started = time.perf_counter()
        limit = top_k or self.settings.retrieval_top_k_dense
        floor = self.settings.retrieval_min_score if min_score is None else min_score

        allowed = self.readable_document_ids(principal, document_ids)
        if not allowed:
            return SearchResult(
                query=query,
                chunks=[],
                answerable=False,
                reason="no_documents_readable",
                top_score=None,
                strategy=self.settings.chunk_strategy,
                embedding_model=self.settings.embedding_model,
                duration_ms=round((time.perf_counter() - started) * 1000, 1),
                candidates=0,
            )

        vector = self.embedder.embed_query(query)
        hits: list = self.vector_store.search(
            organization_id=principal.organization_id,
            vector=vector,
            limit=limit,
            document_ids=allowed,
        )

        chunks: list[RetrievedChunk] = []
        if hits:
            rows = {
                chunk.id: (chunk, document)
                for chunk, document in self.session.execute(
                    select(Chunk, Document)
                    .join(Document, Document.id == Chunk.document_id)
                    .where(
                        Chunk.organization_id == principal.organization_id,
                        Chunk.id.in_([hit.chunk_id for hit in hits]),
                    )
                ).all()
            }
            for hit in hits:
                found = rows.get(hit.chunk_id)
                if found is None:
                    continue
                chunk, document = found
                # A second permission check on the row itself: the id filter above
                # is the primary control, this is the belt to its braces.
                if not self.access.can(principal, document, DocumentPermissionLevel.READ):
                    continue
                chunks.append(
                    RetrievedChunk(
                        chunk_id=chunk.id,
                        document_id=document.id,
                        document_title=document.title or document.filename,
                        page_from=chunk.page_from,
                        page_to=chunk.page_to,
                        score=hit.score,
                        content=chunk.content,
                        section_path=list(chunk.section_path or []),
                        strategy=chunk.strategy,
                        is_parent=bool((chunk.metadata_json or {}).get("is_parent")),
                    )
                )

        top_score = chunks[0].score if chunks else None
        if not chunks:
            reason = "no_indexed_content" if hits else "no_match"
        elif top_score is not None and top_score < floor:
            reason = "below_threshold"
        else:
            reason = None

        return SearchResult(
            query=query,
            chunks=chunks,
            answerable=reason is None,
            reason=reason,
            top_score=top_score,
            strategy=self.settings.chunk_strategy,
            embedding_model=self.settings.embedding_model,
            duration_ms=round((time.perf_counter() - started) * 1000, 1),
            candidates=len(hits),
        )
