"""Retrieval end to end: indexing writes vectors, search reads them, and no
search can see another tenant's or another user's restricted document.

These run the real embedding model, because a fake one would prove only that the
plumbing is connected, not that a query about delivery penalties finds the
penalty clause.
"""

from __future__ import annotations

import pathlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import DeploymentMode
from app.db.models import Chunk, ChunkEmbedding
from tests.conftest import TEST_DB_URL, make_settings, requires_db

pytestmark = [pytest.mark.integration, requires_db]

CORPUS = pathlib.Path(__file__).resolve().parents[2] / "sample_data" / "corpus"
CONTRACT = CORPUS / "contract-alnoor-logistics-2025.pdf"


def upload(api: TestClient, headers: dict[str, str], path: pathlib.Path):
    with path.open("rb") as handle:
        return api.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": (path.name, handle, "application/octet-stream")},
            data={"document_type": "contract"},
        )


@pytest.fixture
def api(db: Session, tmp_path):
    """Retrieval is exercised in demo mode: that is the mode whose vector store
    runs inside PostgreSQL, and the mode the demo stack serves. The Qdrant path
    has its own test against a real Qdrant server."""
    from fastapi.testclient import TestClient

    from app.api.deps import get_session
    from app.main import create_app

    settings = make_settings(
        db={"url": TEST_DB_URL},  # type: ignore[arg-type]
        storage_root=str(tmp_path / "storage"),
        ingestion_inline=True,
        deployment_mode=DeploymentMode.DEMO,
    )
    app = create_app(settings)
    app.dependency_overrides[get_session] = lambda: db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture(scope="module", autouse=True)
def _corpus_exists() -> None:
    if not CORPUS.exists() or not CONTRACT.exists():
        pytest.skip("sample corpus missing; run scripts/generate_corpus.py")


def test_indexing_writes_one_vector_per_embedded_chunk(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    created = upload(api, owner["headers"], CONTRACT)
    assert created.status_code == 201, created.text
    document_id = created.json()["document"]["id"]

    detail = api.get(f"/api/v1/documents/{document_id}", headers=owner["headers"]).json()
    assert detail["status"] == "indexed"
    job = detail["job"]
    assert job["metrics"]["vectors"] > 0
    assert job["metrics"]["chunks"] >= job["metrics"]["vectors"]
    assert job["metrics"]["strategy"] == "structure_aware"

    chunks = db.execute(
        select(func.count()).select_from(Chunk).where(Chunk.document_id == document_id)
    ).scalar_one()
    vectors = db.execute(
        select(func.count())
        .select_from(ChunkEmbedding)
        .where(ChunkEmbedding.document_id == document_id)
    ).scalar_one()
    assert vectors > 0
    # Parent chunks are stored for context but not embedded.
    assert chunks > vectors


def test_a_question_about_the_contract_finds_the_clause(api: TestClient, register_org) -> None:
    owner = register_org()
    upload(api, owner["headers"], CONTRACT)

    response = api.post(
        "/api/v1/retrieval/search",
        headers=owner["headers"],
        json={"query": "What is the penalty for a late delivery?", "top_k": 5},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answerable"] is True, body
    assert body["chunks"], body
    joined = " ".join(chunk["content"] for chunk in body["chunks"])
    assert "penalty" in joined.lower()
    assert all(chunk["page_from"] >= 1 for chunk in body["chunks"])
    assert all(chunk["document_id"] == body["chunks"][0]["document_id"] for chunk in body["chunks"])


def test_search_is_scoped_to_readable_documents(
    api: TestClient, register_org, add_member, db: Session
) -> None:
    """A restricted document's chunks are not retrievable by someone without a grant."""
    owner = register_org()
    analyst = add_member(owner["headers"], role="analyst")
    created = upload(api, owner["headers"], CONTRACT)
    document_id = created.json()["document"]["id"]

    # Restrict the document to the owner's user only: the analyst shares the
    # tenant and the permissions, and must still not retrieve it.
    restricted = api.put(
        f"/api/v1/documents/{document_id}/permissions",
        headers=owner["headers"],
        json={
            "grants": [
                {
                    "subject_type": "user",
                    "subject_id": owner["body"]["user"]["id"],
                    "permission": "read",
                }
            ]
        },
    )
    assert restricted.status_code == 200, restricted.text

    response = api.post(
        "/api/v1/retrieval/search",
        headers=analyst["headers"],
        json={"query": "What is the penalty for a late delivery?", "top_k": 5},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["chunks"] == []
    assert body["answerable"] is False
    assert body["reason"] in {"no_documents_readable", "no_match", "no_indexed_content"}

    # The owner still retrieves it, so the restriction is the difference.
    own = api.post(
        "/api/v1/retrieval/search",
        headers=owner["headers"],
        json={"query": "What is the penalty for a late delivery?", "top_k": 5},
    ).json()
    assert own["chunks"]


def test_another_tenant_cannot_retrieve_this_documents_chunks(
    api: TestClient, register_org
) -> None:
    owner = register_org()
    other = register_org()
    upload(api, owner["headers"], CONTRACT)

    response = api.post(
        "/api/v1/retrieval/search",
        headers=other["headers"],
        json={"query": "What is the penalty for a late delivery?", "top_k": 5},
    )
    assert response.status_code == 200, response.text
    assert response.json()["chunks"] == []


def test_an_unrelated_question_abstains_instead_of_returning_a_nearest_neighbour(
    api: TestClient, register_org
) -> None:
    owner = register_org()
    upload(api, owner["headers"], CONTRACT)

    response = api.post(
        "/api/v1/retrieval/search",
        headers=owner["headers"],
        json={"query": "xylophone tuning fork metallurgy", "top_k": 5, "min_score": 0.9},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answerable"] is False
    assert body["reason"] == "below_threshold"


def test_deleting_a_document_removes_its_vectors(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    created = upload(api, owner["headers"], CONTRACT)
    document_id = created.json()["document"]["id"]
    assert (
        db.execute(
            select(func.count())
            .select_from(ChunkEmbedding)
            .where(ChunkEmbedding.document_id == document_id)
        ).scalar_one()
        > 0
    )

    deleted = api.delete(f"/api/v1/documents/{document_id}", headers=owner["headers"])
    assert deleted.status_code in (200, 204), deleted.text
    assert (
        db.execute(
            select(func.count())
            .select_from(ChunkEmbedding)
            .where(ChunkEmbedding.document_id == document_id)
        ).scalar_one()
        == 0
    )


def test_reindex_produces_identical_chunk_ids(api: TestClient, register_org, db: Session) -> None:
    owner = register_org()
    created = upload(api, owner["headers"], CONTRACT)
    document_id = created.json()["document"]["id"]
    before = sorted(
        str(chunk_id)
        for chunk_id in db.execute(
            select(Chunk.id).where(Chunk.document_id == document_id)
        ).scalars()
    )

    reprocessed = api.post(f"/api/v1/documents/{document_id}/reprocess", headers=owner["headers"])
    assert reprocessed.status_code in (200, 202), reprocessed.text
    after = sorted(
        str(chunk_id)
        for chunk_id in db.execute(
            select(Chunk.id).where(Chunk.document_id == document_id)
        ).scalars()
    )
    assert before == after


def test_the_default_mode_is_the_measured_best(api: TestClient, register_org) -> None:
    """The default is a decision recorded in docs/RETRIEVAL.md, so pin it.

    On the 63-document evaluation set: dense recall@1 0.462, hybrid 0.547,
    hybrid_rerank 0.792. Changing the default without changing that table is how a
    project quietly stops being evidence-led.
    """
    owner = register_org()
    body = api.get("/api/v1/retrieval/config", headers=owner["headers"]).json()
    assert body["mode"] == "hybrid_rerank"


def test_retrieval_config_describes_the_index(api: TestClient, register_org) -> None:
    owner = register_org()
    response = api.get("/api/v1/retrieval/config", headers=owner["headers"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["chunk_strategy"] == "structure_aware"
    assert body["embedding_model"]
    assert body["embedding_dimensions"] == 384
    assert "structure_aware" in body["strategies"]
    assert body["vector_store"] == "demo"
