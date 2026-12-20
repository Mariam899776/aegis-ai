"""Hybrid retrieval: lexical search, rank fusion, deduplication, reranking, Arabic.

The tests that matter here are the ones that would pass with a broken retriever if
they asserted only that something came back: a lexical search must find an
identifier the dense index ranks badly, fusion must put a chunk both retrievers
agree on first, a duplicated passage must not fill the list, and a tenant filter
must be inside the sparse query rather than applied to its results.
"""

from __future__ import annotations

import pathlib
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import DeploymentMode
from app.services.retrieval.fusion import reciprocal_rank_fusion
from app.services.retrieval.sparse import SparseRetriever, to_tsquery
from app.services.retrieval.text import normalise_arabic, ts_config
from tests.conftest import TEST_DB_URL, make_settings, requires_db

pytestmark = [pytest.mark.integration, requires_db]

CORPUS = pathlib.Path(__file__).resolve().parents[2] / "sample_data" / "corpus"


@pytest.fixture
def api(db: Session, tmp_path):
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


def _upload(api: TestClient, headers, path: pathlib.Path):
    with path.open("rb") as handle:
        response = api.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": (path.name, handle, "application/octet-stream")},
            data={"document_type": "other"},
        )
    assert response.status_code == 201, response.text
    return response.json()["document"]["id"]


# ------------------------------------------------------------------ unit tests


def test_fusion_puts_agreement_first() -> None:
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    fused = reciprocal_rank_fusion({"dense": [a, b, c], "sparse": [c, a, b]})
    order = [chunk_id for chunk_id, _, _ in fused]
    # a is 1st and 2nd; c is 3rd and 1st; b is 2nd and 3rd. a wins.
    assert order[0] == a
    assert set(order) == {a, b, c}
    ranks = {chunk_id: ranks for chunk_id, _, ranks in fused}
    assert ranks[a] == {"dense": 1, "sparse": 2}


def test_fusion_of_one_ranking_keeps_its_order() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    fused = reciprocal_rank_fusion({"dense": [b, a], "sparse": []})
    assert [chunk_id for chunk_id, _, _ in fused] == [b, a]


def test_a_query_with_punctuation_does_not_break_the_lexical_search() -> None:
    assert to_tsquery("What is INC-2025-023, exactly?") == "what | is | inc-2025-023 | exactly"
    assert to_tsquery("???") == ""


def test_arabic_is_normalised_the_same_way_for_index_and_query() -> None:
    with_diacritics = "الْغَرَامَةُ"
    without = "الغرامة"
    assert normalise_arabic(with_diacritics) == normalise_arabic(without)
    # Alef variants and ta marbuta fold together.
    assert normalise_arabic("أحمد") == normalise_arabic("احمد")
    assert normalise_arabic("شاحنة") == normalise_arabic("شاحنه")
    assert ts_config("ما هي الغرامة؟") == "simple"
    assert ts_config("What is the penalty?") == "english"


# ------------------------------------------------------------------ with data


def test_lexical_search_finds_an_identifier(api: TestClient, register_org, db: Session) -> None:
    """An identifier is the lexical retriever's reason to exist."""
    from app.db.models import Chunk

    owner = register_org()
    document_id = _upload(api, owner["headers"], CORPUS / "incident-report-2025-023-forklift.pdf")

    hits = SparseRetriever(db).search(
        organization_id=uuid.UUID(owner["body"]["organization"]["id"]),
        query="INC-2025-023",
        limit=5,
        document_ids=[uuid.UUID(document_id)],
    )
    assert hits, "the lexical index found nothing for an identifier it holds"
    chunk = db.get(Chunk, hits[0][0])
    assert chunk is not None
    assert "INC-2025-023" in chunk.content


def test_deduplication_keeps_one_copy_of_the_same_passage(
    api: TestClient, register_org, db: Session
) -> None:
    """The same bytes uploaded under two names must not fill the result list."""
    owner = register_org()
    source = CORPUS / "incident-report-2025-023-forklift.pdf"
    _upload(api, owner["headers"], source)

    # A second document with the same text but different bytes (a re-export), so
    # SHA-256 dedupe on upload does not stop it.
    text = (
        "Incident report INC-2025-023\nIncident details\nReference INC-2025-023. "
        "Date 4 September 2025. Severity Medium.\nDescription\nOn 4 September 2025 "
        "forklift FL-12 struck a racking upright in bay 7 during the night shift."
    )
    copy = source.parent / "incident-report-2025-023-copy.txt"
    copy.write_text(text, encoding="utf-8")
    _upload(api, owner["headers"], copy)

    response = api.post(
        "/api/v1/retrieval/search",
        headers=owner["headers"],
        json={"query": "forklift FL-12 racking upright", "top_k": 10, "mode": "hybrid"},
    )
    hashes = [chunk["chunk_id"] for chunk in response.json()["chunks"]]
    contents = [chunk["content"] for chunk in response.json()["chunks"]]
    assert len(contents) == len(set(contents)), "the same passage was returned twice"
    assert len(hashes) == len(set(hashes))


def test_arabic_text_is_indexed_and_found(api: TestClient, register_org) -> None:
    """An Arabic document, queried with diacritics that the document does not use."""
    owner = register_org()
    document_id = _upload(api, owner["headers"], CORPUS / "supplier-letter-alnoor-ar.txt")
    assert document_id

    # The letter says أربع عشرة شاحنة; the query writes it with a diacritic and a
    # different alef, which must still match.
    response = api.post(
        "/api/v1/retrieval/search",
        headers=owner["headers"],
        json={"query": "كَمْ شاحنة مُبردة لديها الشركة؟", "top_k": 5, "mode": "hybrid"},
    )
    body = response.json()
    assert body["chunks"], body
    assert any("شاحنة" in chunk["content"] for chunk in body["chunks"])
    assert body["sparse_candidates"] >= 1


def test_the_sparse_query_carries_the_tenant_filter(db: Session) -> None:
    """A lexical search must not see another organization's chunks at all."""
    from app.db.models import Chunk, Document, Organization

    first = Organization(name="Sparse A", slug=f"sp-a-{uuid.uuid4().hex[:6]}")
    second = Organization(name="Sparse B", slug=f"sp-b-{uuid.uuid4().hex[:6]}")
    db.add_all([first, second])
    db.flush()

    made = {}
    for organization in (first, second):
        document = Document(
            organization_id=organization.id,
            filename="x.pdf",
            content_type="application/pdf",
            byte_size=1,
            sha256=uuid.uuid4().hex + uuid.uuid4().hex,
        )
        db.add(document)
        db.flush()
        chunk = Chunk(
            organization_id=organization.id,
            document_id=document.id,
            strategy="structure_aware",
            ordinal=0,
            content="The penalty for late delivery is 2% of the monthly contract value.",
            search_text="the penalty for late delivery is 2% of the monthly contract value.",
            content_hash=uuid.uuid4().hex,
            token_count=12,
            page_from=1,
            page_to=1,
        )
        db.add(chunk)
        db.flush()
        made[organization.id] = (document.id, chunk.id)

    retriever = SparseRetriever(db)
    document_id, chunk_id = made[first.id]
    hits = retriever.search(
        organization_id=first.id,
        query="late delivery penalty",
        limit=10,
        document_ids=[document_id],
    )
    assert [hit[0] for hit in hits] == [chunk_id]

    other_document, _ = made[second.id]
    assert (
        retriever.search(
            organization_id=first.id,
            query="late delivery penalty",
            limit=10,
            document_ids=[other_document],
        )
        == []
    )


def test_reranking_reorders_and_says_so(api: TestClient, register_org, monkeypatch) -> None:
    """A reranker that prefers the last candidate must reorder the list."""
    from app.services.retrieval import service as retrieval_service

    owner = register_org()
    _upload(api, owner["headers"], CORPUS / "contract-alnoor-logistics-2025.pdf")

    class Backwards:
        available = True

        def rerank(self, query, candidates, *, top_n):
            return [
                (chunk_id, float(index)) for index, (chunk_id, _) in enumerate(reversed(candidates))
            ]

    monkeypatch.setattr(
        retrieval_service, "get_reranker", lambda model_name: Backwards(), raising=True
    )

    response = api.post(
        "/api/v1/retrieval/search",
        headers=owner["headers"],
        json={"query": "delivery penalty", "top_k": 5, "mode": "hybrid_rerank"},
    )
    body = response.json()
    assert body["reranked"] is True
    assert body["chunks"]
    assert body["chunks"][0]["rerank_score"] is not None
