"""Facts and contradictions: what is detected, and what is deliberately not.

Every negative test here is as important as the positive one. A contradiction engine
that flags everything is worse than one that flags nothing, because a reviewer stops
reading either way.
"""

from __future__ import annotations

import pathlib
import uuid

import pytest

from app.services.risk.contradictions import coverage, find_contradictions
from app.services.risk.facts import extract_facts

pytestmark = pytest.mark.unit

DOC_A = uuid.UUID("aaaaaaaa-1111-4111-8111-111111111111")
DOC_B = uuid.UUID("bbbbbbbb-2222-4222-8222-222222222222")


def fact(text: str, document_id=None, subject=None):
    facts = extract_facts(text, default_subject=subject)
    return [type(item)(**{**item.__dict__, "document_id": document_id}) for item in facts]


def test_a_money_value_is_read_with_its_sentence() -> None:
    facts = extract_facts(
        "The penalty for late delivery is EGP 250,000 under contract NW-C-2025-014."
    )
    assert len(facts) == 1
    assert facts[0].subject == "NW-C-2025-014"
    assert facts[0].attribute == "penalty"
    assert facts[0].value == "250000.00 EGP"
    assert facts[0].quote.startswith("The penalty")


def test_a_sentence_without_an_attribute_yields_nothing() -> None:
    """A number with no owner is a number, not a fact."""
    assert extract_facts("Bay 7 holds 14 pallets and 3 forklifts.") == []


def test_two_dates_in_one_sentence_keep_their_own_attributes() -> None:
    facts = extract_facts(
        "The agreement is effective from 1 January 2026 and expires on 31 December 2026.",
        default_subject="NW-C-2025-014",
    )
    assert [(item.attribute, item.value) for item in facts] == [
        ("effective_date", "2026-01-01"),
        ("expiry_date", "2026-12-31"),
    ]


def test_a_numeric_contradiction_between_two_documents_is_found() -> None:
    facts = fact(
        "The penalty for late delivery is EGP 250,000 under contract NW-C-2025-014.", DOC_A
    ) + fact("The penalty for late delivery is EGP 150,000 under contract NW-C-2025-014.", DOC_B)
    found = find_contradictions(facts)
    assert len(found) == 1
    assert found[0].attribute == "penalty"
    assert {found[0].left.value, found[0].right.value} == {"250000.00 EGP", "150000.00 EGP"}
    assert found[0].severity == "high"
    # Both sides keep the sentence they came from: that is the whole point.
    assert found[0].left.quote and found[0].right.quote


def test_a_date_contradiction_is_found() -> None:
    facts = fact(
        "The agreement expires on 31 December 2026.", DOC_A, subject="NW-C-2025-014"
    ) + fact("The agreement expires on 30 June 2026.", DOC_B, subject="NW-C-2025-014")
    found = find_contradictions(facts)
    assert len(found) == 1
    assert found[0].attribute == "expiry_date"
    assert found[0].kind == "date"


def test_the_same_value_in_two_documents_is_not_a_contradiction() -> None:
    facts = fact(
        "The penalty for late delivery is EGP 250,000 under contract NW-C-2025-014.", DOC_A
    ) + fact("The penalty for late delivery is EGP 250,000 under contract NW-C-2025-014.", DOC_B)
    assert find_contradictions(facts) == []


def test_different_attributes_are_never_compared() -> None:
    facts = fact(
        "The penalty for late delivery is EGP 250,000 under contract NW-C-2025-014.", DOC_A
    ) + fact("The contract value is EGP 150,000 for NW-C-2025-014.", DOC_B)
    assert find_contradictions(facts) == []


def test_different_subjects_are_never_compared() -> None:
    facts = fact(
        "The penalty for late delivery is EGP 250,000 under contract NW-C-2025-014.", DOC_A
    ) + fact("The penalty for late delivery is EGP 150,000 under contract NW-C-2025-015.", DOC_B)
    assert find_contradictions(facts) == []


def test_two_values_in_one_document_are_not_reported_as_a_cross_document_conflict() -> None:
    facts = fact(
        "The penalty for late delivery is EGP 250,000 under contract NW-C-2025-014. "
        "A second clause sets the penalty at EGP 150,000 for NW-C-2025-014.",
        DOC_A,
    )
    assert find_contradictions(facts) == []


def test_the_result_is_deterministic_for_the_same_facts() -> None:
    facts = fact(
        "The penalty for late delivery is EGP 250,000 under contract NW-C-2025-014.", DOC_A
    ) + fact("The penalty for late delivery is EGP 150,000 under contract NW-C-2025-014.", DOC_B)
    first = find_contradictions(facts)
    second = find_contradictions(list(reversed(facts)))
    assert [item.key for item in first] == [item.key for item in second]


def test_coverage_says_what_was_compared() -> None:
    facts = fact(
        "The penalty for late delivery is EGP 250,000 under contract NW-C-2025-014.", DOC_A
    ) + fact("The agreement expires on 31 December 2026.", DOC_B, subject="NW-C-2025-014")
    assert coverage(facts) == {"date": 1, "money": 1}


# ------------------------------------------------------------------ the register


from datetime import date  # noqa: E402

from app.services.risk.register import (  # noqa: E402
    BANDS,
    DocumentFacts,
    band_for,
    build_register,
)

TODAY = date(2026, 12, 20)


def document(
    title: str,
    document_type: str = "other",
    *,
    facts=(),
    document_id=None,
) -> DocumentFacts:
    return DocumentFacts(
        document_id=document_id or uuid.uuid4(),
        title=title,
        document_type=document_type,
        page_count=1,
        facts=tuple(facts),
    )


def contract_facts(text: str, document_id=None, subject="NW-C-2025-014"):
    return fact(text, document_id or uuid.uuid4(), subject=subject)


def test_the_score_is_severity_times_likelihood_and_the_bands_are_contiguous() -> None:
    assert band_for(1) == "low"
    assert band_for(4) == "low"
    assert band_for(5) == "medium"
    assert band_for(8) == "medium"
    assert band_for(9) == "high"
    assert band_for(12) == "high"
    assert band_for(13) == "critical"
    assert band_for(16) == "critical"
    # The ranges must cover 1..16 with no gap, or a score could raise.
    covered = [value for low, high, _ in BANDS for value in range(low, high + 1)]
    assert covered == list(range(1, 17))


def test_a_penalty_produces_a_contractual_risk_with_its_sentence() -> None:
    facts = contract_facts(
        "The penalty for late delivery is EGP 250,000 under contract NW-C-2025-014."
    )
    register = build_register((document("Contract", "contract", facts=facts),), [], today=TODAY)
    penalty = [item for item in register.items if item.code == "penalty_exposure"]
    assert len(penalty) == 1
    assert penalty[0].severity == 3 and penalty[0].likelihood == 2
    assert penalty[0].score == 6 and penalty[0].band == "medium"
    assert penalty[0].evidence[0].quote.startswith("The penalty")
    assert penalty[0].evidence[0].document_id is not None


def test_a_document_with_nothing_readable_produces_no_risk_but_is_reported() -> None:
    """The register must abstain, and must say that it abstained."""
    register = build_register((document("A memo with no figures"),), [], today=TODAY)
    codes = {item.code for item in register.items}
    assert "penalty_exposure" not in codes
    assert "value_at_stake" not in codes
    assert register.documents_without_facts == 1
    # What it could not read is itself a documentary risk, with the document attached.
    documentary = [item for item in register.items if item.code == "no_readable_facts"]
    assert len(documentary) == 1
    assert documentary[0].evidence[0].document_title == "A memo with no figures"
    assert any(entry["code"] == "penalty_exposure" for entry in register.skipped)


def test_an_expired_contract_is_critical_and_a_near_one_is_high() -> None:
    expired = contract_facts("The agreement expires on 30 June 2026.")
    soon = contract_facts("The agreement expires on 31 January 2027.")
    register = build_register(
        (
            document("Old contract", "contract", facts=expired),
            document("Current contract", "contract", facts=soon),
        ),
        [],
        today=TODAY,
    )
    bands = {item.code: item.band for item in register.items}
    assert bands["contract_expired"] == "critical"
    assert bands["contract_expiring"] == "high"


def test_an_expiry_far_away_is_not_a_risk() -> None:
    far = contract_facts("The agreement expires on 31 December 2028.")
    register = build_register((document("Long contract", "contract", facts=far),), [], today=TODAY)
    assert not [item for item in register.items if item.code.startswith("contract_expir")]


def test_a_contradiction_becomes_a_contractual_risk_with_both_sentences() -> None:
    left = fact("The penalty for late delivery is EGP 250,000 under contract NW-C-2025-014.", DOC_A)
    right = fact(
        "The penalty for late delivery is EGP 150,000 under contract NW-C-2025-014.", DOC_B
    )
    contradictions = find_contradictions(left + right)
    register = build_register(
        (
            document("Contract A", "contract", facts=left, document_id=DOC_A),
            document("Contract B", "contract", facts=right, document_id=DOC_B),
        ),
        contradictions,
        today=TODAY,
    )
    items = [item for item in register.items if item.code == "contradictory_terms"]
    assert len(items) == 1
    assert items[0].severity == 4 and items[0].band == "high"
    assert len(items[0].evidence) == 2
    assert {item.document_title for item in items[0].evidence} == {"Contract A", "Contract B"}


def test_the_register_is_deterministic_and_ordered_by_score() -> None:
    facts = contract_facts(
        "The penalty for late delivery is EGP 250,000 under contract NW-C-2025-014. "
        "The agreement expires on 30 June 2026."
    )
    documents = (
        document("Contract", "contract", facts=facts),
        document("Incident", "incident_report"),
    )
    first = build_register(documents, [], today=TODAY)
    second = build_register(tuple(reversed(documents)), [], today=TODAY)
    assert [item.key for item in first.items] == [item.key for item in second.items]
    scores = [item.score for item in first.items]
    assert scores == sorted(scores, reverse=True)


def test_every_risk_cites_evidence() -> None:
    """The rule the milestone is built on: no risk without a sentence behind it."""
    facts = contract_facts(
        "The penalty for late delivery is EGP 250,000 under contract NW-C-2025-014."
    )
    register = build_register(
        (document("Contract", "contract", facts=facts), document("Audit", "audit_report")),
        [],
        today=TODAY,
    )
    assert register.items
    for item in register.items:
        assert item.evidence, f"{item.code} has no evidence"
        assert all(entry.quote for entry in item.evidence), item.code


# ------------------------------------------------------------- against the database


from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db.models import AuditLog, RiskItem  # noqa: E402
from tests.conftest import requires_db  # noqa: E402

CORPUS = pathlib.Path(__file__).resolve().parents[2] / "sample_data" / "corpus"


def upload(api: TestClient, headers: dict[str, str], path: pathlib.Path):
    with path.open("rb") as handle:
        return api.post(
            "/api/v1/documents",
            headers=headers,
            files={"file": (path.name, handle, "application/octet-stream")},
            data={"document_type": "contract"},
        )


@pytest.mark.integration
@requires_db
def test_the_register_is_built_from_the_documents_and_cites_them(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    assert (
        upload(api, owner["headers"], CORPUS / "contract-alnoor-logistics-2025.pdf").status_code
        == 201
    )

    built = api.post("/api/v1/risks/register", headers=owner["headers"])
    assert built.status_code == 200, built.text
    body = built.json()
    assert body["documents"] >= 1
    assert body["items"] >= 1

    listed = api.get("/api/v1/risks", headers=owner["headers"]).json()
    assert listed
    for item in listed:
        assert item["evidence"], item["code"]
        assert item["score"] == item["severity"] * item["likelihood"]
        assert item["status"] == "open"


@pytest.mark.integration
@requires_db
def test_building_twice_updates_and_does_not_duplicate(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    upload(api, owner["headers"], CORPUS / "contract-alnoor-logistics-2025.pdf")
    first = api.post("/api/v1/risks/register", headers=owner["headers"]).json()
    second = api.post("/api/v1/risks/register", headers=owner["headers"]).json()
    assert first["created"] == second["updated"]
    assert second["created"] == 0
    rows = db.execute(select(RiskItem)).scalars().all()
    keys = [row.key for row in rows]
    assert len(keys) == len(set(keys))


@pytest.mark.integration
@requires_db
def test_a_review_is_recorded_and_an_impossible_transition_is_refused(
    api: TestClient, register_org, db: Session
) -> None:
    owner = register_org()
    upload(api, owner["headers"], CORPUS / "contract-alnoor-logistics-2025.pdf")
    api.post("/api/v1/risks/register", headers=owner["headers"])
    risk = api.get("/api/v1/risks", headers=owner["headers"]).json()[0]

    started = api.post(
        f"/api/v1/risks/{risk['id']}/review",
        headers=owner["headers"],
        json={"action": "start_review", "note": "looking at it"},
    )
    assert started.status_code == 200, started.text
    assert started.json()["status"] == "reviewing"

    accepted = api.post(
        f"/api/v1/risks/{risk['id']}/review",
        headers=owner["headers"],
        json={"action": "accept"},
    )
    assert accepted.json()["status"] == "accepted"

    refused = api.post(
        f"/api/v1/risks/{risk['id']}/review",
        headers=owner["headers"],
        json={"action": "start_review"},
    )
    assert refused.status_code == 400

    entries = [row for row in db.execute(select(AuditLog)).scalars() if row.action == "risk.review"]
    assert len(entries) == 2
    assert entries[-1].details["from"] == "reviewing"
    assert entries[-1].details["to"] == "accepted"


@pytest.mark.integration
@requires_db
def test_another_tenant_sees_no_risks(api: TestClient, register_org, db: Session) -> None:
    """Another organization sees nothing: risk rows are tenant-scoped like every other table."""
    first = register_org()
    second = register_org()
    upload(api, first["headers"], CORPUS / "contract-alnoor-logistics-2025.pdf")
    api.post("/api/v1/risks/register", headers=first["headers"])
    risk = api.get("/api/v1/risks", headers=first["headers"]).json()[0]

    assert api.get("/api/v1/risks", headers=second["headers"]).json() == []
    assert api.get(f"/api/v1/risks/{risk['id']}", headers=second["headers"]).status_code == 404
