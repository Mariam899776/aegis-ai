"""Building and reading the knowledge graph.

Two properties matter and both are enforced here rather than described:

* **Provenance.** Every edge is written with the chunk, page and sentence it was
  read from. There is no code path that creates a relationship without them.
* **Permissions.** Traversal resolves the readable document ids first and passes
  them into the query, so an edge supported only by a document the caller cannot
  read is not returned - not hidden afterwards, never fetched.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.errors import NotFoundError
from app.db.models import Chunk, Document, Entity, EntityAlias, Relationship
from app.db.repositories.documents import DocumentRepository
from app.services.graph.extract import ExtractedEntity, extract, normalise
from app.services.tenancy.service import Principal


@dataclass
class GraphNode:
    id: uuid.UUID
    kind: str
    name: str
    merged_into_id: uuid.UUID | None = None


@dataclass
class GraphEdge:
    id: uuid.UUID
    predicate: str
    subject: GraphNode
    object: GraphNode
    document_id: uuid.UUID
    document_title: str
    chunk_id: uuid.UUID
    page: int
    quote: str
    confidence: float


@dataclass
class Traversal:
    root: GraphNode
    nodes: list[GraphNode] = field(default_factory=list)
    edges: list[GraphEdge] = field(default_factory=list)
    depth_reached: int = 0
    truncated: bool = False


class GraphService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.documents = DocumentRepository(session)

    # -- writing -------------------------------------------------------------

    def _upsert_entity(
        self,
        organization_id: uuid.UUID,
        entity: ExtractedEntity,
        chunk_id: uuid.UUID,
    ) -> Entity:
        existing = self.session.execute(
            select(Entity).where(
                Entity.organization_id == organization_id,
                Entity.kind == entity.kind,
                Entity.normalized_name == entity.normalized,
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        row = Entity(
            organization_id=organization_id,
            kind=entity.kind,
            name=entity.name,
            normalized_name=entity.normalized,
            first_chunk_id=chunk_id,
        )
        self.session.add(row)
        self.session.flush()
        self.session.add(
            EntityAlias(
                organization_id=organization_id,
                entity_id=row.id,
                alias=entity.name,
                normalized_alias=entity.normalized,
                source_chunk_id=chunk_id,
            )
        )
        self.session.flush()
        return row

    def index_document(self, document: Document) -> tuple[int, int]:
        """Extract entities and edges from a document's chunks.

        Called from the ingestion pipeline, so the graph is built from the same
        chunks retrieval uses and an edge always points at text that exists.
        """
        chunks = list(
            self.session.execute(
                select(Chunk).where(Chunk.document_id == document.id).order_by(Chunk.ordinal)
            ).scalars()
        )
        if not chunks:
            return (0, 0)

        # The document's own reference is the context for sentences that name only
        # one other entity.
        context: ExtractedEntity | None = None
        for chunk in chunks:
            found = extract(chunk.content)
            reference = next(
                (entity for entity in found.entities if entity.kind == "document_reference"), None
            )
            if reference is not None:
                context = reference
                break

        entity_ids: dict[tuple[str, str], uuid.UUID] = {}
        edges_written = 0
        for chunk in chunks:
            extraction = extract(chunk.content, context=context)
            # The session runs with autoflush=False, so the duplicate check below
            # cannot see edges added earlier in this loop. A sentence that repeats
            # inside one chunk would then be inserted twice and the unique
            # constraint would abort the whole document, so the chunk's own edges
            # are tracked here.
            written: set[tuple[uuid.UUID, str, uuid.UUID]] = set()
            for entity in extraction.entities:
                row = self._upsert_entity(document.organization_id, entity, chunk.id)
                entity_ids[(entity.kind, entity.normalized)] = row.id
            for edge in extraction.edges:
                subject_id = entity_ids.get((edge.subject.kind, edge.subject.normalized))
                object_id = entity_ids.get((edge.object.kind, edge.object.normalized))
                if subject_id is None or object_id is None or subject_id == object_id:
                    continue
                key = (subject_id, edge.predicate, object_id)
                if key in written:
                    continue
                written.add(key)
                duplicate = self.session.execute(
                    select(Relationship.id).where(
                        Relationship.organization_id == document.organization_id,
                        Relationship.subject_id == subject_id,
                        Relationship.predicate == edge.predicate,
                        Relationship.object_id == object_id,
                        Relationship.source_chunk_id == chunk.id,
                    )
                ).scalar_one_or_none()
                if duplicate is not None:
                    continue
                self.session.add(
                    Relationship(
                        organization_id=document.organization_id,
                        subject_id=subject_id,
                        predicate=edge.predicate,
                        object_id=object_id,
                        confidence=edge.confidence,
                        source_chunk_id=chunk.id,
                        document_id=document.id,
                        page=chunk.page_from,
                        quote=edge.quote,
                    )
                )
                edges_written += 1
        self.session.flush()
        return (len(entity_ids), edges_written)

    def forget_document(self, organization_id: uuid.UUID, document_id: uuid.UUID) -> int:
        result = self.session.execute(
            delete(Relationship).where(
                Relationship.organization_id == organization_id,
                Relationship.document_id == document_id,
            )
        )
        return int(result.rowcount or 0)

    # -- reading -------------------------------------------------------------

    def find_entities(
        self, principal: Principal, query: str, *, limit: int = 20
    ) -> list[GraphNode]:
        needle = normalise(query)
        if not needle:
            return []
        rows = self.session.execute(
            select(Entity)
            .where(
                Entity.organization_id == principal.organization_id,
                Entity.merged_into_id.is_(None),
                Entity.normalized_name.contains(needle),
            )
            .order_by(Entity.normalized_name)
            .limit(limit)
        ).scalars()
        return [GraphNode(row.id, row.kind, row.name, row.merged_into_id) for row in rows]

    def entity(self, principal: Principal, entity_id: uuid.UUID) -> Entity:
        row = self.session.execute(
            select(Entity).where(
                Entity.organization_id == principal.organization_id, Entity.id == entity_id
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Entity not found.")
        return row

    def traverse(
        self,
        principal: Principal,
        entity_id: uuid.UUID,
        *,
        depth: int = 2,
        node_cap: int = 40,
    ) -> Traversal:
        depth = max(1, min(depth, 3))
        root = self.entity(principal, entity_id)

        allowed_documents = set(
            self.documents.readable_ids(
                principal.organization_id,
                principal.user_id,
                principal.role_id,
                unrestricted=principal.can("documents:manage"),
            )
        )

        if not allowed_documents:
            # No readable document means no readable edge. Return the root alone
            # rather than querying for edges that could only come from documents
            # the caller cannot read.
            return Traversal(
                root=GraphNode(root.id, root.kind, root.name),
                nodes=[GraphNode(root.id, root.kind, root.name)],
            )

        nodes: dict[uuid.UUID, GraphNode] = {root.id: GraphNode(root.id, root.kind, root.name)}
        edges: dict[uuid.UUID, GraphEdge] = {}
        frontier = {root.id}
        reached = 0
        truncated = False

        for level in range(1, depth + 1):
            if not frontier:
                break
            if len(nodes) >= node_cap:
                truncated = True
                break
            subject = aliased(Entity)
            obj = aliased(Entity)
            rows = self.session.execute(
                select(Relationship, subject, obj, Document)
                .join(subject, subject.id == Relationship.subject_id)
                .join(obj, obj.id == Relationship.object_id)
                .join(Document, Document.id == Relationship.document_id)
                .where(
                    Relationship.organization_id == principal.organization_id,
                    Relationship.document_id.in_(allowed_documents),
                    or_(
                        Relationship.subject_id.in_(frontier),
                        Relationship.object_id.in_(frontier),
                    ),
                )
                .limit(node_cap * 4)
            ).all()

            next_frontier: set[uuid.UUID] = set()
            for relationship, subject_row, object_row, document in rows:
                if len(nodes) >= node_cap:
                    truncated = True
                    break
                for entity_row in (subject_row, object_row):
                    if entity_row.id not in nodes:
                        nodes[entity_row.id] = GraphNode(
                            entity_row.id, entity_row.kind, entity_row.name
                        )
                        next_frontier.add(entity_row.id)
                edges[relationship.id] = GraphEdge(
                    id=relationship.id,
                    predicate=relationship.predicate,
                    subject=nodes[subject_row.id],
                    object=nodes[object_row.id],
                    document_id=document.id,
                    document_title=document.title or document.filename,
                    chunk_id=relationship.source_chunk_id,
                    page=relationship.page,
                    quote=relationship.quote,
                    confidence=relationship.confidence,
                )
            reached = level
            frontier = next_frontier

        # The same statement can appear in several chunks of one document (a repeated
        # paragraph, a chunk overlap, a re-upload), and the unique constraint is per
        # chunk. For display and for a path, one edge per (subject, predicate, object)
        # per document, with its first evidence, is the honest unit: the rest are the
        # same claim. The same claim in a *different* document is separate evidence and
        # is kept, so deduplication never hides who else supports it.
        deduped: dict[tuple[uuid.UUID, str, uuid.UUID, uuid.UUID], GraphEdge] = {}
        for edge in edges.values():
            deduped.setdefault(
                (edge.subject.id, edge.predicate, edge.object.id, edge.document_id), edge
            )
        unique_edges = list(deduped.values())

        return Traversal(
            root=nodes[root.id],
            nodes=list(nodes.values()),
            edges=unique_edges,
            depth_reached=reached,
            truncated=truncated,
        )

    # -- resolution ----------------------------------------------------------

    def merge(self, principal: Principal, source_id: uuid.UUID, target_id: uuid.UUID) -> Entity:
        """Point one entity at another. Reversible: nothing is rewritten."""
        if source_id == target_id:
            raise ValueError("An entity cannot be merged into itself.")
        source = self.entity(principal, source_id)
        target = self.entity(principal, target_id)
        source.merged_into_id = target.id
        source.merged_at = datetime.now(timezone.utc)
        self.session.flush()
        return source

    def unmerge(self, principal: Principal, source_id: uuid.UUID) -> Entity:
        source = self.entity(principal, source_id)
        source.merged_into_id = None
        source.merged_at = None
        self.session.flush()
        return source

    def add_alias(self, principal: Principal, entity_id: uuid.UUID, alias: str) -> EntityAlias:
        entity = self.entity(principal, entity_id)
        row = EntityAlias(
            organization_id=principal.organization_id,
            entity_id=entity.id,
            alias=alias,
            normalized_alias=normalise(alias),
        )
        self.session.add(row)
        self.session.flush()
        return row
