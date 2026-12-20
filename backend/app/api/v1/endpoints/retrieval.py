"""Retrieval: what the index is configured to do, and searching it.

Both routes go through :class:`RetrievalService`, so the tenant filter and the
document-level permission filter are the same ones the ingestion pipeline wrote
against. There is no route here that can search across tenants.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_permissions
from app.schemas.retrieval import (
    RetrievalConfigOut,
    RetrievalSearchIn,
    RetrievalSearchOut,
    RetrievedChunkOut,
)
from app.services.retrieval.service import RetrievalService
from app.services.tenancy.service import Principal

router = APIRouter(prefix="/retrieval", tags=["retrieval"])


def get_retrieval(request: Request, session: Session = Depends(get_session)) -> RetrievalService:
    return RetrievalService(session, request.app.state.settings)


@router.get("/config", response_model=RetrievalConfigOut, summary="Retrieval configuration")
def retrieval_config(
    retrieval: RetrievalService = Depends(get_retrieval),
    principal: Principal = Depends(require_permissions("documents:read")),
) -> RetrievalConfigOut:
    return RetrievalConfigOut.model_validate(retrieval.config())


@router.post("/search", response_model=RetrievalSearchOut, summary="Search the chunk index")
def retrieval_search(
    payload: RetrievalSearchIn,
    retrieval: RetrievalService = Depends(get_retrieval),
    principal: Principal = Depends(require_permissions("documents:read")),
) -> RetrievalSearchOut:
    result = retrieval.search(
        principal,
        payload.query,
        top_k=payload.top_k,
        document_ids=payload.document_ids,
        min_score=payload.min_score,
        mode=payload.mode,
    )
    return RetrievalSearchOut(
        query=result.query,
        answerable=result.answerable,
        reason=result.reason,
        top_score=result.top_score,
        strategy=result.strategy,
        embedding_model=result.embedding_model,
        duration_ms=result.duration_ms,
        candidates=result.candidates,
        mode=result.mode,
        sparse_candidates=result.sparse_candidates,
        reranked=result.reranked,
        chunks=[
            RetrievedChunkOut(
                chunk_id=chunk.chunk_id,
                document_id=chunk.document_id,
                document_title=chunk.document_title,
                page_from=chunk.page_from,
                page_to=chunk.page_to,
                score=round(chunk.score, 4),
                content=chunk.content,
                section_path=chunk.section_path,
                strategy=chunk.strategy,
                is_parent=chunk.is_parent,
                dense_rank=chunk.dense_rank,
                sparse_rank=chunk.sparse_rank,
                fused_score=chunk.fused_score,
                rerank_score=chunk.rerank_score,
            )
            for chunk in result.chunks
        ],
    )
