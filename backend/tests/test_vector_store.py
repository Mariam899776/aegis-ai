"""Vector store contract: both implementations, one set of expectations."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy.orm import Session

from app.services.vector.base import VectorPoint
from app.services.vector.memory_store import MemoryVectorStore
from app.services.vector.postgres_store import PostgresVectorStore
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, requires_db]


def _chunk(db: Session, organization_id: uuid.UUID, document_id: uuid.UUID) -> uuid.UUID:
    """A real chunk row: chunk_embeddings carries a foreign key to chunks."""
    from app.db.models import Chunk

    chunk = Chunk(
        organization_id=organization_id,
        document_id=document_id,
        strategy="test",
        ordinal=0,
        content="text",
        content_hash=uuid.uuid4().hex,
        token_count=1,
        page_from=1,
        page_to=1,
    )
    db.add(chunk)
    db.flush()
    return chunk.id


def _point(
    organization_id: uuid.UUID,
    document_id: uuid.UUID,
    vector: list[float],
    chunk_id: uuid.UUID | None = None,
) -> VectorPoint:
    return VectorPoint(
        chunk_id=chunk_id or uuid.uuid4(),
        document_id=document_id,
        organization_id=organization_id,
        vector=vector,
        payload={"chunk_id": "x"},
    )


@pytest.fixture
def org_ids(db: Session):
    """Two organizations, because isolation is the property under test."""
    from app.db.models import Document, Organization

    first = Organization(name="Vector Org A", slug=f"vec-a-{uuid.uuid4().hex[:6]}")
    second = Organization(name="Vector Org B", slug=f"vec-b-{uuid.uuid4().hex[:6]}")
    db.add_all([first, second])
    db.flush()
    doc_a = Document(
        organization_id=first.id,
        filename="a.pdf",
        content_type="application/pdf",
        byte_size=1,
        sha256="1" * 64,
    )
    doc_b = Document(
        organization_id=second.id,
        filename="b.pdf",
        content_type="application/pdf",
        byte_size=1,
        sha256="2" * 64,
    )
    db.add_all([doc_a, doc_b])
    db.flush()
    return first.id, second.id, doc_a.id, doc_b.id


def test_search_returns_nearest_first(db: Session, org_ids) -> None:
    org_a, _, doc_a, _ = org_ids
    store = PostgresVectorStore(db, "test-model")
    store.ensure_ready(3)
    near = _point(org_a, doc_a, [1.0, 0.0, 0.0], _chunk(db, org_a, doc_a))
    far = _point(org_a, doc_a, [0.0, 1.0, 0.0], _chunk(db, org_a, doc_a))
    store.upsert([near, far])

    hits = store.search(organization_id=org_a, vector=[1.0, 0.1, 0.0], limit=2)
    assert hits[0].chunk_id == near.chunk_id
    assert hits[0].score > hits[1].score


def test_search_never_crosses_organizations(db: Session, org_ids) -> None:
    org_a, org_b, doc_a, doc_b = org_ids
    store = PostgresVectorStore(db, "test-model")
    mine = _point(org_a, doc_a, [1.0, 0.0, 0.0], _chunk(db, org_a, doc_a))
    theirs = _point(org_b, doc_b, [1.0, 0.0, 0.0], _chunk(db, org_b, doc_b))
    store.upsert([mine, theirs])

    hits = store.search(organization_id=org_a, vector=[1.0, 0.0, 0.0], limit=10)
    assert [hit.chunk_id for hit in hits] == [mine.chunk_id]
    assert store.count(org_a) == 1
    assert store.count(org_b) == 1


def test_delete_document_removes_only_its_vectors(db: Session, org_ids) -> None:
    org_a, _, doc_a, _ = org_ids
    store = PostgresVectorStore(db, "test-model")
    store.upsert(
        [
            _point(org_a, doc_a, [1.0, 0.0, 0.0], _chunk(db, org_a, doc_a)),
            _point(org_a, doc_a, [0.0, 1.0, 0.0], _chunk(db, org_a, doc_a)),
        ]
    )
    assert store.count(org_a) == 2

    removed = store.delete_document(org_a, doc_a)
    assert removed == 2
    assert store.count(org_a) == 0


def test_upsert_replaces_a_chunk_rather_than_duplicating_it(db: Session, org_ids) -> None:
    org_a, _, doc_a, _ = org_ids
    store = PostgresVectorStore(db, "test-model")
    point = _point(org_a, doc_a, [1.0, 0.0, 0.0], _chunk(db, org_a, doc_a))
    store.upsert([point])
    store.upsert([point])
    assert store.count(org_a) == 1


def test_memory_store_obeys_the_same_contract() -> None:
    org_a, org_b = uuid.uuid4(), uuid.uuid4()
    doc_a, doc_b = uuid.uuid4(), uuid.uuid4()
    store = MemoryVectorStore()
    store.ensure_ready(2)
    mine = _point(org_a, doc_a, [1.0, 0.0])
    theirs = _point(org_b, doc_b, [1.0, 0.0])
    store.upsert([mine, theirs])

    hits = store.search(organization_id=org_a, vector=[1.0, 0.0], limit=5)
    assert [hit.chunk_id for hit in hits] == [mine.chunk_id]
    assert store.delete_document(org_a, doc_a) == 1
    assert store.count(org_a) == 0
