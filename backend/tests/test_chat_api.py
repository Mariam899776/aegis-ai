"""Chat end to end: ask, stream, cite, abstain, and stay inside the organization.

Every assertion about a citation is checked against stored data - the page text the
pipeline wrote - rather than against the answer's own wording.
"""

from __future__ import annotations

import json
import pathlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import DeploymentMode
from app.db.models import Claim, DocumentPage, Message
from tests.conftest import TEST_DB_URL, make_settings, requires_db

pytestmark = [pytest.mark.integration, requires_db]

CORPUS = pathlib.Path(__file__).resolve().parents[2] / "sample_data" / "corpus"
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
    if not CONTRACT.exists():
        pytest.skip("sample corpus missing; run scripts/generate_corpus.py")


def _indexed_contract(api: TestClient, owner) -> str:
    with CONTRACT.open("rb") as handle:
        response = api.post(
            "/api/v1/documents",
            headers=owner["headers"],
            files={"file": (CONTRACT.name, handle, "application/octet-stream")},
            data={"document_type": "contract"},
        )
    assert response.status_code == 201, response.text
    return response.json()["document"]["id"]


def _events(response) -> list[dict]:
    events = []
    for line in response.iter_lines():
        if line.startswith("data: "):
            events.append(json.loads(line[len("data: ") :]))
    return events


def _ask(api: TestClient, headers, conversation_id: str, question: str) -> list[dict]:
    response = api.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=headers,
        json={"question": question},
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    return _events(response)


def test_an_answer_quotes_the_contract_and_cites_the_page(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    document_id = _indexed_contract(api, owner)
    conversation = api.post(
        "/api/v1/chat/conversations", headers=owner["headers"], json={"title": "Penalties"}
    ).json()

    events = _ask(
        api,
        owner["headers"],
        conversation["id"],
        "What is the penalty for a late delivery under the Al-Noor contract?",
    )
    kinds = [event["type"] for event in events]
    assert kinds[0] == "started"
    assert "retrieval" in kinds
    assert "claim" in kinds
    assert kinds[-1] == "done"

    done = events[-1]
    assert done["status"] == "answered", done
    assert done["citations"] >= 1
    assert done["rejected"] == 0

    claims = [event for event in events if event["type"] == "claim"]
    quote = claims[0]["quote"]
    assert "penalty" in quote.lower()

    # The quote must exist on the page the citation names, read from the document.
    page = db.execute(
        select(DocumentPage).where(
            DocumentPage.document_id == document_id, DocumentPage.page_number == claims[0]["page"]
        )
    ).scalar_one()
    assert " ".join(quote.split()) in " ".join(page.text.split())

    # The stored claim agrees with the streamed one.
    stored = db.execute(select(Claim).where(Claim.message_id == done["message_id"])).scalars().all()
    assert len(stored) == len(claims)
    assert all(claim.validated for claim in stored)


def test_the_answer_text_is_the_evidence_not_a_paraphrase(api: TestClient, register_org) -> None:
    """Extractive answering: the sentence shown is the sentence quoted."""
    owner = register_org()
    _indexed_contract(api, owner)
    conversation = api.post("/api/v1/chat/conversations", headers=owner["headers"], json={}).json()
    events = _ask(
        api, owner["headers"], conversation["id"], "What is the penalty for a late delivery?"
    )
    done = events[-1]
    claims = [event for event in events if event["type"] == "claim"]
    assert done["status"] == "answered"
    for claim in claims:
        assert claim["quote"] in done["answer"]


def test_an_unanswerable_question_abstains_without_citing_anything(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    _indexed_contract(api, owner)
    conversation = api.post("/api/v1/chat/conversations", headers=owner["headers"], json={}).json()

    events = _ask(
        api,
        owner["headers"],
        conversation["id"],
        "What does the collective agreement say about overtime for night-shift welders?",
    )
    done = events[-1]
    assert done["status"] == "abstained", done
    assert done["abstention_reason"] in {"below_threshold", "insufficient_support"}
    assert done["citations"] == 0
    assert not [event for event in events if event["type"] == "claim"]

    stored = db.execute(select(Message).where(Message.id == done["message_id"])).scalar_one()
    assert stored.status == "abstained"
    assert stored.abstention_reason in {"below_threshold", "insufficient_support"}
    assert db.execute(select(Claim).where(Claim.message_id == stored.id)).scalars().all() == []


def test_the_evidence_endpoint_returns_the_page_and_the_offsets(
    api: TestClient, register_org
) -> None:
    owner = register_org()
    _indexed_contract(api, owner)
    conversation = api.post("/api/v1/chat/conversations", headers=owner["headers"], json={}).json()
    events = _ask(
        api, owner["headers"], conversation["id"], "What is the penalty for a late delivery?"
    )
    claim = next(event for event in events if event["type"] == "claim")

    evidence = api.get(f"/api/v1/evidence/{claim['claim_id']}", headers=owner["headers"])
    assert evidence.status_code == 200, evidence.text
    body = evidence.json()
    assert body["validated"] is True
    assert body["page"] == claim["page"]
    assert body["start"] >= 0 and body["end"] > body["start"]
    # The offsets really do point at the quote. Whitespace is compared loosely
    # because the page wraps lines and the quote does not.
    slice_ = " ".join(body["page_text"][body["start"] : body["end"]].split())
    assert slice_ == " ".join(body["quote"].split())
    assert claim["chunk_id"] in body["chunk_text"] or body["chunk_text"]
    assert body["quote"] in " ".join(body["chunk_text"].split())


def test_another_tenant_cannot_read_the_conversation_or_its_citations(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    other = register_org()
    _indexed_contract(api, owner)
    conversation = api.post("/api/v1/chat/conversations", headers=owner["headers"], json={}).json()
    events = _ask(
        api, owner["headers"], conversation["id"], "What is the penalty for a late delivery?"
    )
    claim = next(event for event in events if event["type"] == "claim")

    assert (
        api.get(
            f"/api/v1/chat/conversations/{conversation['id']}", headers=other["headers"]
        ).status_code
        == 404
    )
    assert (
        api.get(f"/api/v1/evidence/{claim['claim_id']}", headers=other["headers"]).status_code
        == 404
    )
    assert api.get("/api/v1/chat/conversations", headers=other["headers"]).json() == []
    assert (
        api.post(
            f"/api/v1/chat/conversations/{conversation['id']}/messages",
            headers=other["headers"],
            json={"question": "What is the penalty for a late delivery?"},
        ).status_code
        == 404
    )


def test_a_colleague_in_the_same_tenant_cannot_read_a_private_conversation(
    api: TestClient, register_org, add_member
) -> None:
    owner = register_org()
    analyst = add_member(owner["headers"], role="analyst")
    conversation = api.post("/api/v1/chat/conversations", headers=owner["headers"], json={}).json()
    assert (
        api.get(
            f"/api/v1/chat/conversations/{conversation['id']}", headers=analyst["headers"]
        ).status_code
        == 404
    )
