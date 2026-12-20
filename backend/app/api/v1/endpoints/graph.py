"""The knowledge graph: what it knows, and the evidence for each edge.

Every edge returned by these routes carries the document, chunk, page and sentence
it was read from. Traversal is bounded (depth <= 3, node cap) and permission-aware:
an edge supported only by a document the caller cannot read is never fetched.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_permissions
from app.schemas.graph import AliasIn, EdgeOut, EntityOut, MergeIn, TraversalOut
from app.services.graph.service import GraphNode, GraphService
from app.services.tenancy.service import Principal

router = APIRouter(prefix="/graph", tags=["graph"])


def _node(node: GraphNode) -> EntityOut:
    return EntityOut(id=node.id, kind=node.kind, name=node.name, merged_into_id=node.merged_into_id)


@router.get("/entities", response_model=list[EntityOut], summary="Find entities by name")
def find_entities(
    q: str = Query(min_length=2, max_length=200),
    limit: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_session),
    principal: Principal = Depends(require_permissions("documents:read")),
) -> list[EntityOut]:
    return [_node(node) for node in GraphService(session).find_entities(principal, q, limit=limit)]


@router.get(
    "/entities/{entity_id}",
    response_model=TraversalOut,
    summary="Traverse from an entity, with the evidence for every edge",
)
def traverse(
    entity_id: uuid.UUID,
    depth: int = Query(default=2, ge=1, le=3),
    node_cap: int = Query(default=40, ge=2, le=200),
    session: Session = Depends(get_session),
    principal: Principal = Depends(require_permissions("documents:read")),
) -> TraversalOut:
    result = GraphService(session).traverse(principal, entity_id, depth=depth, node_cap=node_cap)
    return TraversalOut(
        root=_node(result.root),
        nodes=[_node(node) for node in result.nodes],
        edges=[
            EdgeOut(
                id=edge.id,
                predicate=edge.predicate,
                subject=_node(edge.subject),
                object=_node(edge.object),
                document_id=edge.document_id,
                document_title=edge.document_title,
                chunk_id=edge.chunk_id,
                page=edge.page,
                quote=edge.quote,
                confidence=edge.confidence,
            )
            for edge in result.edges
        ],
        depth_reached=result.depth_reached,
        truncated=result.truncated,
    )


@router.post(
    "/entities/{entity_id}/merge",
    response_model=EntityOut,
    summary="Merge an entity into another (reversible)",
)
def merge(
    entity_id: uuid.UUID,
    payload: MergeIn,
    session: Session = Depends(get_session),
    principal: Principal = Depends(require_permissions("documents:manage")),
) -> EntityOut:
    service = GraphService(session)
    entity = service.merge(principal, entity_id, payload.target_id)
    session.commit()
    return EntityOut(
        id=entity.id, kind=entity.kind, name=entity.name, merged_into_id=entity.merged_into_id
    )


@router.delete(
    "/entities/{entity_id}/merge",
    response_model=EntityOut,
    summary="Undo a merge",
)
def unmerge(
    entity_id: uuid.UUID,
    session: Session = Depends(get_session),
    principal: Principal = Depends(require_permissions("documents:manage")),
) -> EntityOut:
    service = GraphService(session)
    entity = service.unmerge(principal, entity_id)
    session.commit()
    return EntityOut(id=entity.id, kind=entity.kind, name=entity.name, merged_into_id=None)


@router.post(
    "/entities/{entity_id}/aliases",
    response_model=EntityOut,
    summary="Record another name for an entity",
)
def add_alias(
    entity_id: uuid.UUID,
    payload: AliasIn,
    session: Session = Depends(get_session),
    principal: Principal = Depends(require_permissions("documents:write")),
) -> EntityOut:
    service = GraphService(session)
    service.add_alias(principal, entity_id, payload.alias)
    entity = service.entity(principal, entity_id)
    session.commit()
    return EntityOut(id=entity.id, kind=entity.kind, name=entity.name, merged_into_id=None)
