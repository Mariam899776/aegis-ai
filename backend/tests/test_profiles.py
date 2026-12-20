"""Supplier profiles: derived, sourced, and honest about what it cannot see.

The profile is read-only and computed on request. These tests check three things that
matter more than the shape of the JSON: that every line cites a document, that a document
naming no supplier is counted rather than dropped, and that a profile request does not
rewrite the register.
"""

from __future__ import annotations

import pathlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import RiskItem
from tests.conftest import requires_db

pytestmark = pytest.mark.integration

CORPUS = pathlib.Path(__file__).resolve().parents[2] / "sample_data" / "corpus"


def upload(api: TestClient, headers: dict[str, str], name: str, document_type: str):
    with (CORPUS / name).open("rb") as handle:
        return api.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": (name, handle, "application/octet-stream")},
            data={"document_type": document_type},
        )


@requires_db
def test_a_supplier_profile_cites_the_documents_it_came_from(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    assert (
        upload(api, owner["headers"], "contract-alnoor-logistics-2025.pdf", "contract").status_code
        == 201
    )
    assert (
        upload(
            api, owner["headers"], "audit-report-2025-q4-procurement.pdf", "audit_report"
        ).status_code
        == 201
    )

    listed = api.get("/api/v1/profiles/suppliers", headers=owner["headers"])
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["suppliers"], body
    assert body["corpus"]["documents"] >= 2

    name = body["suppliers"][0]["name"]
    profile = api.get(f"/api/v1/profiles/suppliers/{name}", headers=owner["headers"])
    assert profile.status_code == 200, profile.text
    detail = profile.json()
    assert detail["documents"]
    for row in detail["documents"]:
        assert row["document_id"] and row["title"]
    for contract in detail["contracts"]:
        assert contract["quote"] and contract["document_title"]
    for risk in detail["risks"]:
        assert risk["evidence"], risk["code"]


@requires_db
def test_an_unknown_supplier_is_a_404_not_an_empty_profile(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    response = api.get("/api/v1/profiles/suppliers/No Such Supplier", headers=owner["headers"])
    assert response.status_code == 404


@requires_db
def test_a_document_with_no_recognised_supplier_is_counted_not_dropped(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    uploaded = upload(api, owner["headers"], "safety-policy-2023-04-conveyors.txt", "safety_policy")
    assert uploaded.status_code == 201, uploaded.text
    body = api.get("/api/v1/profiles/suppliers", headers=owner["headers"]).json()
    assert body["corpus"]["documents"] >= 1
    assert body["corpus"]["documents_without_supplier"] >= 1


@requires_db
def test_reading_a_profile_does_not_write_the_register(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    upload(api, owner["headers"], "contract-alnoor-logistics-2025.pdf", "contract")
    before = db.execute(select(RiskItem)).scalars().all()
    api.get("/api/v1/profiles/suppliers", headers=owner["headers"])
    after = db.execute(select(RiskItem)).scalars().all()
    assert len(before) == len(after) == 0
