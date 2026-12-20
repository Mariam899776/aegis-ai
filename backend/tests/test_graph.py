"""The knowledge graph: provenance, permissions, reversible merges.

The properties under test are the ones that make a graph trustworthy: an edge that
cannot exist without its evidence, a traversal that cannot walk through a document
the caller may not read, and a merge that can be undone exactly.
"""

from __future__ import annotations

import pathlib
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import DeploymentMode
from app.db.models import Chunk, Entity, Relationship
from app.services.graph.extract import extract
from tests.conftest import TEST_DB_URL, make_settings, requires_db

pytestmark = [pytest.mark.integration, requires_db]

CORPUS = pathlib.Path(__file__).resolve().parents[2] / "sample_data" / "corpus"
INCIDENT = CORPUS / "incident-report-2025-023-forklift.pdf"
CONTRACT = CORPUS / "contract-alnoor-logistics-2025.pdf"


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


@pytest.fixture(scope="module", autouse=True)
def _corpus_exists() -> None:
    if not INCIDENT.exists():
        pytest.skip("sample corpus missing; run scripts/generate_corpus.py")


def _upload(api: TestClient, headers, path: pathlib.Path) -> str:
    with path.open("rb") as handle:
        response = api.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": (path.name, handle, "application/octet-stream")},
            data={"document_type": "other"},
        )
    assert response.status_code == 201, response.text
    return response.json()["document"]["id"]


# --------------------------------------------------------------- extraction


def test_extraction_keeps_the_sentence_it_read() -> None:
    text = (
        "Incident report INC-2025-023 recorded that forklift FL-12 struck a racking upright "
        "in bay 7 during the night shift."
    )
    result = extract(text)
    assert result.entities
    assert result.edges
    for edge in result.edges:
        assert edge.quote == text
        assert edge.quote.strip()


def test_a_wrapped_line_does_not_cut_the_quote_in_half() -> None:
    """A single newline is a line wrap, not the end of a sentence.

    PDF text arrives wrapped at the page width. Splitting there produced edges whose
    quote stopped mid-sentence ("...during the"), which is a citation that cannot be
    checked against the page it cites.
    """
    text = (
        "Al-Noor Logistics was the transport supplier on site, and its drivers\n"
        "unloaded the pallets in bay 7 during the night shift, report INC-2025-023."
    )
    result = extract(text)
    assert result.edges, "the wrapped sentence produced no edge at all"
    for edge in result.edges:
        assert "\n" not in edge.quote
        assert edge.quote.endswith("."), f"quote stops mid-sentence: {edge.quote!r}"
        assert "night shift" in edge.quote


def test_an_identifier_is_one_entity_not_two() -> None:
    result = extract("Reference INC-2025-023. Date 4 September 2025. Severity Medium.")
    names = {entity.name for entity in result.entities}
    assert "INC-2025-023" in names
    # The year inside the reference must not become an equipment tag.
    assert not any(name in {"2025", "INC-2025"} for name in names)


# --------------------------------------------------------------- provenance


def test_every_edge_has_a_chunk_page_and_quote(api: TestClient, register_org, db: Session) -> None:
    owner = register_org()
    _upload(api, owner["headers"], INCIDENT)

    edges = db.execute(select(Relationship)).scalars().all()
    assert edges, "no relationships were extracted from an incident report"
    for edge in edges:
        assert edge.source_chunk_id is not None
        assert edge.document_id is not None
        assert edge.page >= 1
        assert edge.quote.strip(), "an edge was written without the sentence that supports it"
        chunk = db.get(Chunk, edge.source_chunk_id)
        assert chunk is not None
        # The quote is in the chunk it claims to come from.
        assert " ".join(edge.quote.split()) in " ".join(chunk.content.split())


def test_the_database_refuses_an_edge_without_a_chunk(db: Session) -> None:
    """Provenance is a constraint, not a convention."""
    from app.db.models import Organization

    organization = Organization(name="No Provenance", slug=f"np-{uuid.uuid4().hex[:6]}")
    db.add(organization)
    db.flush()
    entity = Entity(
        organization_id=organization.id,
        kind="organization",
        name="Ghost Ltd",
        normalized_name="ghost ltd",
    )
    db.add(entity)
    db.flush()

    broken = Relationship(
        organization_id=organization.id,
        subject_id=entity.id,
        predicate="supplies",
        object_id=entity.id,
        confidence=0.5,
        source_chunk_id=None,  # type: ignore[arg-type]
        document_id=uuid.uuid4(),
        page=1,
        quote="",
    )
    db.add(broken)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


# --------------------------------------------------------------- traversal


def test_traversal_returns_edges_with_their_evidence(api: TestClient, register_org) -> None:
    owner = register_org()
    _upload(api, owner["headers"], INCIDENT)
    _upload(api, owner["headers"], CONTRACT)

    found = api.get(
        "/api/v1/graph/entities", headers=owner["headers"], params={"q": "Al-Noor"}
    ).json()
    assert found, "the supplier named in the documents is not in the graph"
    entity_id = found[0]["id"]

    traversal = api.get(
        f"/api/v1/graph/entities/{entity_id}",
        headers=owner["headers"],
        params={"depth": 2},
    )
    assert traversal.status_code == 200, traversal.text
    body = traversal.json()
    assert body["root"]["id"] == entity_id
    assert body["edges"], "the entity has no relationships, so the graph proves nothing"
    for edge in body["edges"]:
        assert edge["quote"]
        assert edge["page"] >= 1
        assert edge["document_title"]
    assert body["depth_reached"] >= 1


def test_a_claim_repeated_across_chunks_is_one_edge_per_document(
    api: TestClient, register_org, db: Session, tmp_path: pathlib.Path
) -> None:
    """One claim is one edge per document, and a second document is still evidence.

    A repeated paragraph, a chunk overlap and a re-upload all write the same
    (subject, predicate, object) once per chunk, because the unique constraint is per
    chunk. The view collapses those, but it must not collapse two documents into one:
    that would hide who else supports the claim.
    """
    owner = register_org()
    sentence = (
        "Incident report INC-2025-023 recorded that forklift FL-12 struck a racking "
        "upright in bay 7 during the night shift."
    )
    # Two documents, byte-for-byte different (the library dedupes identical content) but
    # carrying the same claim.
    for name, tail in (("repeat-a.txt", ""), ("repeat-b.txt", "\n\nFiled as a copy.")):
        path = tmp_path / name
        path.write_text("\n\n".join([sentence] * 20) + tail, encoding="utf-8")
        _upload(api, owner["headers"], path)

    found = api.get(
        "/api/v1/graph/entities", headers=owner["headers"], params={"q": "FL-12"}
    ).json()
    assert found, "the forklift tag is not in the graph"
    entity_id = found[0]["id"]

    body = api.get(
        f"/api/v1/graph/entities/{entity_id}",
        headers=owner["headers"],
        params={"depth": 2},
    ).json()
    assert body["edges"]

    seen: dict[tuple[str, str, str, str], int] = {}
    for edge in body["edges"]:
        key = (
            edge["subject"]["id"],
            edge["predicate"],
            edge["object"]["id"],
            edge["document_id"],
        )
        seen[key] = seen.get(key, 0) + 1
    repeated = {key: count for key, count in seen.items() if count > 1}
    assert not repeated, f"the same claim is shown more than once per document: {repeated}"

    # The rows are still there: the collapse is in the view, not a loss of provenance.
    rows = db.execute(select(Relationship)).scalars().all()
    assert len(rows) > len(body["edges"])

    # Two documents support these claims, and both are still represented.
    assert len({key[3] for key in seen}) == 2


def test_traversal_never_walks_through_an_unreadable_document(
    api: TestClient, register_org, add_member
) -> None:
    owner = register_org()
    analyst = add_member(owner["headers"], role="analyst")
    document_id = _upload(api, owner["headers"], INCIDENT)

    # Before the restriction the analyst can see the incident's edges.
    entity = api.get(
        "/api/v1/graph/entities", headers=analyst["headers"], params={"q": "INC-2025-023"}
    ).json()
    assert entity
    before = api.get(f"/api/v1/graph/entities/{entity[0]['id']}", headers=analyst["headers"]).json()
    assert before["edges"]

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

    after = api.get(f"/api/v1/graph/entities/{entity[0]['id']}", headers=analyst["headers"]).json()
    assert after["edges"] == [], "an edge supported only by a restricted document was returned"
    assert after["nodes"], "the root entity should still be visible"


def test_another_tenant_sees_no_entities(api: TestClient, register_org) -> None:
    owner = register_org()
    other = register_org()
    _upload(api, owner["headers"], INCIDENT)

    assert (
        api.get("/api/v1/graph/entities", headers=other["headers"], params={"q": "Al-Noor"}).json()
        == []
    )
    entity = api.get(
        "/api/v1/graph/entities", headers=owner["headers"], params={"q": "Al-Noor"}
    ).json()[0]
    assert (
        api.get(f"/api/v1/graph/entities/{entity['id']}", headers=other["headers"]).status_code
        == 404
    )


# --------------------------------------------------------------- resolution


def test_a_merge_is_recorded_and_can_be_undone(api: TestClient, register_org) -> None:
    owner = register_org()
    _upload(api, owner["headers"], CONTRACT)

    entities = api.get(
        "/api/v1/graph/entities", headers=owner["headers"], params={"q": "Al-Noor"}
    ).json()
    assert len(entities) >= 1
    source = entities[0]
    target = api.get(
        "/api/v1/graph/entities", headers=owner["headers"], params={"q": "Northwind"}
    ).json()
    assert target, "the client organization should be an entity"

    merged = api.post(
        f"/api/v1/graph/entities/{source['id']}/merge",
        headers=owner["headers"],
        json={"target_id": target[0]["id"]},
    )
    assert merged.status_code == 200, merged.text
    assert merged.json()["merged_into_id"] == target[0]["id"]

    # A merged entity no longer appears as its own node in name search.
    names = [
        entity["id"]
        for entity in api.get(
            "/api/v1/graph/entities", headers=owner["headers"], params={"q": "Al-Noor"}
        ).json()
    ]
    assert source["id"] not in names

    undone = api.delete(f"/api/v1/graph/entities/{source['id']}/merge", headers=owner["headers"])
    assert undone.status_code == 200, undone.text
    assert undone.json()["merged_into_id"] is None
    names = [
        entity["id"]
        for entity in api.get(
            "/api/v1/graph/entities", headers=owner["headers"], params={"q": "Al-Noor"}
        ).json()
    ]
    assert source["id"] in names, "unmerging did not restore the entity"


def test_deleting_a_document_removes_the_edges_it_supported(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    document_id = _upload(api, owner["headers"], INCIDENT)
    assert (
        db.execute(select(Relationship).where(Relationship.document_id == uuid.UUID(document_id)))
        .scalars()
        .all()
    )

    deleted = api.delete(f"/api/v1/documents/{document_id}", headers=owner["headers"])
    assert deleted.status_code in (200, 204), deleted.text
    assert (
        db.execute(select(Relationship).where(Relationship.document_id == uuid.UUID(document_id)))
        .scalars()
        .all()
        == []
    )
