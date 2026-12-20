"""The acceptance test for Milestone 7: a question vector retrieval cannot answer.

The question is: *what penalty rate applies to the supplier named in the incident
involving FL-12?* Answering it needs two documents and two joins - the incident
report names the equipment and the supplier, the contract carries the rate - and no
single chunk contains both halves. Dense retrieval returns chunks, so at best it
returns the two halves separately and leaves the join to the reader; the graph
returns a path whose every edge carries the sentence it came from.

The test asserts both halves of that claim: that vector-only retrieval cannot
produce the answer from any one chunk, and that the graph path can.
"""

from __future__ import annotations

import pathlib
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import DeploymentMode
from tests.conftest import TEST_DB_URL, make_settings, requires_db

pytestmark = [pytest.mark.integration, requires_db]

ROOT = pathlib.Path(__file__).resolve().parents[2]
CORPUS = ROOT / "sample_data" / "corpus"
EVAL_CORPUS = ROOT / "sample_data" / "corpus-eval"
QUESTION = "What penalty rate applies to the supplier named in the incident involving FL-12?"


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
    if not (CORPUS / "incident-report-2025-023-forklift.pdf").exists():
        pytest.skip("sample corpus missing; run scripts/generate_corpus.py")


def _upload(api: TestClient, headers, path: pathlib.Path) -> str:
    with path.open("rb") as handle:
        response = api.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": (path.name, handle, "application/octet-stream")},
            data={"document_type": "other"},
        )
    assert response.status_code == 201, f"{path.name}: {response.text[:200]}"
    return response.json()["document"]["id"]


def _prepare(api: TestClient, headers) -> None:
    _upload(api, headers, CORPUS / "incident-report-2025-023-forklift.pdf")
    _upload(api, headers, CORPUS / "contract-alnoor-logistics-2025.pdf")
    # Distractors, so retrieval has something to be confused by.
    for name in (
        "contract-horizon-2025.pdf",
        "contract-delta-2025.pdf",
        "contract-nile-2024.pdf",
        "incident-inc-2025-101.pdf",
        "incident-inc-2025-104.pdf",
    ):
        path = EVAL_CORPUS / name
        if path.exists():
            _upload(api, headers, path)


def test_vector_retrieval_cannot_answer_in_one_chunk(api: TestClient, register_org) -> None:
    owner = register_org()
    _prepare(api, owner["headers"])

    response = api.post(
        "/api/v1/retrieval/search",
        headers=owner["headers"],
        json={"query": QUESTION, "top_k": 5, "mode": "hybrid"},
    )
    body = response.json()
    assert body["chunks"], body
    # The answer needs the equipment reference and the rate in the same place.
    joined = [
        chunk["content"]
        for chunk in body["chunks"]
        if "FL-12" in chunk["content"]
        and re.search(r"\d+% of the monthly contract value", chunk["content"])
    ]
    assert joined == [], (
        "a single retrieved chunk already contains both halves, so this question does not "
        "demonstrate a multi-hop need"
    )


def test_the_graph_path_answers_it_with_evidence(api: TestClient, register_org) -> None:
    owner = register_org()
    _prepare(api, owner["headers"])

    equipment = api.get(
        "/api/v1/graph/entities", headers=owner["headers"], params={"q": "FL-12"}
    ).json()
    assert equipment, "the equipment tag from the incident report is not in the graph"
    equipment_id = equipment[0]["id"]

    traversal = api.get(
        f"/api/v1/graph/entities/{equipment_id}",
        headers=owner["headers"],
        params={"depth": 2, "node_cap": 60},
    ).json()

    names = {node["name"] for node in traversal["nodes"]}
    assert any(
        "Al-Noor" in name for name in names
    ), f"the path from FL-12 does not reach the supplier; nodes were {sorted(names)}"
    for edge in traversal["edges"]:
        assert edge["quote"], "an edge on the path has no supporting sentence"
        assert edge["chunk_id"] and edge["page"] >= 1

    # Hop two and three: supplier -> the contract it is party to -> the rate the
    # contract sets. The rate sentence does not name the supplier, so this is a
    # genuine join rather than a sentence both halves happen to share.
    supplier = next(node for node in traversal["nodes"] if "Al-Noor" in node["name"])
    second = api.get(
        f"/api/v1/graph/entities/{supplier['id']}",
        headers=owner["headers"],
        params={"depth": 3, "node_cap": 60},
    ).json()
    amounts = [
        node["name"]
        for node in second["nodes"]
        if node["kind"] == "amount" and "2%" in node["name"]
    ]
    assert amounts, (
        "the path from the supplier does not reach the contract's penalty rate; "
        f"nodes were {sorted(node['name'] for node in second['nodes'])}"
    )
    # The rate is on an edge that points at a contract document.
    supporting = [
        edge
        for edge in second["edges"]
        if "2%" in edge["object"]["name"] or "2%" in edge["subject"]["name"]
    ]
    assert supporting
    assert any("contract" in edge["document_title"].lower() for edge in supporting)
