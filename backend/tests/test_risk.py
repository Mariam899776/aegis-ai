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
from app.services.risk.facts import audit_finding, extract_facts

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

from app.services.risk.facts import Fact  # noqa: E402
from app.services.risk.nli import DEFAULT_THRESHOLD, Judgement  # noqa: E402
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
    equipment=(),
    unresolved_cause: bool = False,
    open_finding: bool = False,
) -> DocumentFacts:
    return DocumentFacts(
        document_id=document_id or uuid.uuid4(),
        title=title,
        document_type=document_type,
        page_count=1,
        facts=tuple(facts),
        equipment=tuple(equipment),
        unresolved_cause=unresolved_cause,
        cause_quote="the cause is not yet determined" if unresolved_cause else "",
        open_finding=open_finding,
        open_finding_quote="the finding remains open" if open_finding else "",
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


def test_one_closed_incident_is_history_not_a_risk() -> None:
    """A library that has ever had an incident must not sit permanently at medium."""
    register = build_register(
        (document("Incident 023", "incident_report", equipment=("FL-12",)),), [], today=TODAY
    )
    assert not [item for item in register.items if item.category == "safety"]
    assert any(entry["code"] == "safety" for entry in register.skipped)


def test_the_same_equipment_in_two_incidents_is_a_safety_risk() -> None:
    register = build_register(
        (
            document("Incident 017", "incident_report", equipment=("CV-304",)),
            document("Incident 040", "incident_report", equipment=("CV-304",)),
        ),
        [],
        today=TODAY,
    )
    items = [item for item in register.items if item.code == "recurring_equipment_fault"]
    assert len(items) == 1
    assert items[0].subject == "CV-304"
    assert items[0].severity == 4 and items[0].band == "high"
    assert len(items[0].evidence) == 2


def test_an_incident_with_an_open_cause_is_a_risk() -> None:
    register = build_register(
        (document("Incident 031", "incident_report", unresolved_cause=True),), [], today=TODAY
    )
    items = [item for item in register.items if item.code == "unresolved_cause"]
    assert len(items) == 1
    assert items[0].evidence[0].quote


def test_audit_material_alone_is_not_a_compliance_risk_but_an_open_finding_is() -> None:
    quiet = build_register((document("Audit Q4", "audit_report"),), [], today=TODAY)
    assert not [item for item in quiet.items if item.category == "compliance"]
    assert any(entry["code"] == "open_audit_finding" for entry in quiet.skipped)

    loud = build_register(
        (document("Audit Q4", "audit_report", open_finding=True),), [], today=TODAY
    )
    items = [item for item in loud.items if item.code == "open_audit_finding"]
    assert len(items) == 1
    assert items[0].evidence[0].quote


def test_a_contract_value_out_of_line_with_the_corpus_is_a_financial_risk() -> None:
    values = (
        contract_facts("The contract value is EGP 100,000 for NW-C-2025-014."),
        contract_facts("The contract value is EGP 120,000 for NW-C-2025-015."),
        contract_facts("The contract value is EGP 900,000 for NW-C-2025-016."),
    )
    register = build_register(
        tuple(
            document(f"Contract {index}", "contract", facts=facts)
            for index, facts in enumerate(values)
        ),
        [],
        today=TODAY,
    )
    outliers = [item for item in register.items if item.code == "value_outlier"]
    assert len(outliers) == 1
    assert "900,000" in outliers[0].title


def test_a_stated_contract_value_alone_is_not_a_financial_risk() -> None:
    facts = contract_facts("The contract value is EGP 100,000 for NW-C-2025-014.")
    register = build_register((document("Contract", "contract", facts=facts),), [], today=TODAY)
    assert not [item for item in register.items if item.category == "financial"]
    assert any(entry["code"] == "value_outlier" for entry in register.skipped)


def test_the_coverage_warning_is_marked_as_coverage_not_a_contract_risk() -> None:
    register = build_register((document("A memo with no figures"),), [], today=TODAY)
    coverage = [item for item in register.items if item.nature == "coverage"]
    assert len(coverage) == 1
    assert coverage[0].category == "documentary"
    assert all(item.nature == "risk" for item in register.items if item is not coverage[0])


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


def test_three_documents_disagreeing_on_one_figure_are_one_risk_with_three_statements() -> None:
    """Merging by (subject, attribute) is also what keeps the entry's key unique."""
    values = ("250,000", "150,000", "310,000")
    facts = [
        entry
        for value in values
        for entry in fact(
            f"The penalty for late delivery is EGP {value} under contract NW-C-2025-014.",
            uuid.uuid4(),
            subject="NW-C-2025-014",
        )
    ]
    register = build_register(
        tuple(
            document(f"Contract {index}", "contract", facts=[entry])
            for index, entry in enumerate(facts)
        ),
        find_contradictions(facts),
        today=TODAY,
    )
    items = [item for item in register.items if item.code == "contradictory_terms"]
    assert len(items) == 1
    assert len(items[0].evidence) == 3
    keys = [item.key for item in register.items]
    assert len(keys) == len(set(keys))


def test_two_spellings_of_one_subject_are_one_disagreement_not_two_entries() -> None:
    left = fact(
        "The penalty for late delivery is EGP 250,000 under contract NW-C-2025-014.",
        uuid.uuid4(),
        subject="Northwind Industrial Group",
    )
    right = fact(
        "The penalty for late delivery is EGP 150,000 under contract NW-C-2025-014.",
        uuid.uuid4(),
        subject="northwind industrial group",
    )
    documents = (
        document("Contract A", "contract", facts=left),
        document("Contract B", "contract", facts=right),
    )
    register = build_register(documents, find_contradictions(left + right), today=TODAY)
    items = [item for item in register.items if item.code == "contradictory_terms"]
    assert len(items) == 1


def test_two_figures_contradicted_on_one_contract_are_two_entries_with_two_keys() -> None:
    money = [
        entry
        for value in ("250,000", "150,000")
        for entry in fact(
            f"The penalty for late delivery is EGP {value} under contract NW-C-2025-014.",
            uuid.uuid4(),
            subject="NW-C-2025-014",
        )
    ]
    days = [
        entry
        for value in ("30 days", "45 days")
        for entry in fact(
            f"Payment is due within {value} under contract NW-C-2025-014.",
            uuid.uuid4(),
            subject="NW-C-2025-014",
        )
    ]
    documents = tuple(
        document(f"Document {index}", "contract", facts=[entry])
        for index, entry in enumerate(money + days)
    )
    register = build_register(documents, find_contradictions(money + days), today=TODAY)
    items = [item for item in register.items if item.code == "contradictory_terms"]
    assert len(items) >= 1
    keys = [item.key for item in register.items]
    assert len(keys) == len(set(keys))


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


def test_the_same_passage_arriving_twice_is_cited_once() -> None:
    """Overlapping chunks repeat a sentence; one statement cited twice is not two."""
    sentence = "The contract runs from 1 February 2025 to 31 January 2026."
    first = extract_facts(sentence, default_subject="NW-C-2025-014")
    twice = first + [type(item)(**{**item.__dict__}) for item in first]
    register = build_register((document("Contract", "contract", facts=twice),), [], today=TODAY)
    item = [item for item in register.items if item.code == "contract_expired"][0]
    assert len(item.evidence) == 1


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


def test_a_recurring_fault_cites_the_sentence_and_page_that_named_the_equipment() -> None:
    def incident(title: str, page: int, sentence: str) -> DocumentFacts:
        return DocumentFacts(
            document_id=uuid.uuid4(),
            title=title,
            document_type="incident_report",
            page_count=3,
            equipment=("CV-304",),
            equipment_mentions=(("CV-304", page, sentence),),
        )

    register = build_register(
        (
            incident("Incident 017", 2, "The CV-304 conveyor belt jammed on 14 March."),
            incident("Incident 040", 1, "Conveyor CV-304 stopped again on 2 June."),
        ),
        [],
        today=TODAY,
    )
    item = [item for item in register.items if item.code == "recurring_equipment_fault"][0]
    assert {entry.page for entry in item.evidence} == {2, 1}
    assert all("CV-304" in entry.quote for entry in item.evidence)


def test_a_recurrence_without_a_sentence_does_not_invent_a_page() -> None:
    """A tag with no sentence behind it still cites the document, and no page it lacks."""
    documents = (
        document("Incident 017", "incident_report", equipment=("CV-304",)),
        document("Incident 040", "incident_report", equipment=("CV-304",)),
    )
    item = [
        item
        for item in build_register(documents, [], today=TODAY).items
        if item.code == "recurring_equipment_fault"
    ][0]
    assert all(entry.page is None for entry in item.evidence)


# --------------------------------------------------- how a contract states its term


@pytest.mark.parametrize(
    "sentence",
    [
        "The contract runs from 1 February 2025 to 31 January 2026.",
        "This agreement is valid from 1 February 2025 until 31 January 2026.",
        "The term is from 1 February 2025 through 31 January 2026.",
        "The contract is in force from 1 February 2025 up to 31 January 2026.",
    ],
)
def test_a_stated_term_yields_an_effective_date_and_an_expiry(sentence: str) -> None:
    """The ordinary way a contract states its term, in the four phrasings the corpus uses."""
    facts = extract_facts(sentence, default_subject="NW-C-2025-014")
    assert [(item.attribute, item.value) for item in facts] == [
        ("effective_date", "2025-02-01"),
        ("expiry_date", "2026-01-31"),
    ]


def test_a_term_and_a_value_in_one_sentence_are_read_separately() -> None:
    facts = extract_facts(
        "The contract runs from 1 February 2025 to 31 January 2026. Its total value is "
        "EGP 4,850,000, invoiced monthly in arrears.",
        default_subject="NW-C-2025-014",
    )
    assert {(item.attribute, item.value) for item in facts} == {
        ("effective_date", "2025-02-01"),
        ("expiry_date", "2026-01-31"),
        ("contract_value", "4850000.00 EGP"),
    }


def test_an_expiry_phrased_without_the_word_expires_is_still_read() -> None:
    facts = extract_facts("The agreement expires 31 January 2026.", default_subject="NW-C-1")
    assert [(item.attribute, item.value) for item in facts] == [("expiry_date", "2026-01-31")]


@pytest.mark.parametrize(
    ("text", "open_", "reason"),
    [
        (
            "Finding 1. The delivery penalty was calculated at 1.5% of the monthly value, "
            "which does not match the rate stated in the contract.",
            True,
            "the document states a finding and records no closure",
        ),
        (
            "Finding 1 remains open. The penalty calculation does not match the contract.",
            True,
            "the document states the finding is still open",
        ),
        (
            "Finding 1. The penalty calculation was wrong. This finding was closed on "
            "4 November 2025 after remediation.",
            False,
            "the document records its findings as closed",
        ),
        (
            "This review covered procurement for the period 1 July to 30 September.",
            False,
            "the document states no finding",
        ),
    ],
)
def test_an_audit_finding_is_open_only_when_the_document_says_so_or_records_no_closure(
    text: str, open_: bool, reason: str
) -> None:
    """Silence is not a clean bill of health, and a closure is not an open finding."""
    is_open, quote, why = audit_finding(text)
    assert (is_open, why) == (open_, reason)
    if open_:
        assert quote


# ------------------------------------------------------- prose contradictions


def prose(quote: str, subject: str, attribute: str, document_id=None):
    return [
        type(item)(
            **{
                **item.__dict__,
                "document_id": document_id or uuid.uuid4(),
                "quote": quote,
                "subject": subject,
                "attribute": attribute,
                "kind": "prose",
            }
        )
        for item in [
            Fact(
                subject=subject,
                attribute=attribute,
                kind="prose",
                value="",
                value_text="",
                quote=quote,
            )
        ]
    ]


class SaysContradict:
    def judge(self, premise, hypothesis, threshold=DEFAULT_THRESHOLD):
        return Judgement("contradict", 0.93, False, "test judge: contradictory")


class SaysNothing:
    def judge(self, premise, hypothesis, threshold=DEFAULT_THRESHOLD):
        return Judgement(None, 0.4, True, "test judge: abstained")


def test_two_documents_holding_opposite_positions_in_prose_are_a_risk() -> None:
    left = prose("The finding remains open.", "NW-C-2025-014", "finding_status", DOC_A)
    right = prose("The finding was closed.", "NW-C-2025-014", "finding_status", DOC_B)
    register = build_register(
        (
            document("Audit A", "audit_report", facts=left, document_id=DOC_A),
            document("Audit B", "audit_report", facts=right, document_id=DOC_B),
        ),
        [],
        today=TODAY,
        judge=SaysContradict(),
    )
    items = [item for item in register.items if item.code == "contradictory_prose"]
    assert len(items) == 1
    assert len(items[0].evidence) == 2
    assert items[0].severity == 4 and items[0].likelihood == 2


def test_a_prose_abstention_is_reported_rather_than_read_as_agreement() -> None:
    left = prose("The finding remains open.", "NW-C-2025-014", "finding_status", DOC_A)
    right = prose("The finding was closed.", "NW-C-2025-014", "finding_status", DOC_B)
    register = build_register(
        (
            document("Audit A", "audit_report", facts=left, document_id=DOC_A),
            document("Audit B", "audit_report", facts=right, document_id=DOC_B),
        ),
        [],
        today=TODAY,
        judge=SaysNothing(),
    )
    assert not [item for item in register.items if item.code == "contradictory_prose"]
    entry = [entry for entry in register.skipped if entry["code"] == "contradictory_prose"][0]
    assert "1 abstained" in entry["reason"]
    assert "not a clean pair" in entry["reason"]


def test_with_no_prose_pairs_the_register_says_prose_is_not_checked() -> None:
    register = build_register((document("Contract", "contract"),), [], today=TODAY)
    entry = [entry for entry in register.skipped if entry["code"] == "contradictory_prose"][0]
    assert "not detected" in entry["reason"]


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
def test_the_corpus_contracts_state_their_term_and_the_audit_report_its_findings(
    api: TestClient, register_org, db: Session
) -> None:
    """The corpus, read end to end: a term stated as a range, and a finding left open."""
    owner = register_org()
    for name, kind in (
        ("contract-alnoor-logistics-2025.pdf", "contract"),
        ("audit-report-2025-q4-procurement.pdf", "audit_report"),
    ):
        with (CORPUS / name).open("rb") as handle:
            uploaded = api.post(
                "/api/v1/documents",
                headers=owner["headers"],
                files={"file": (name, handle, "application/octet-stream")},
                data={"document_type": kind},
            )
        assert uploaded.status_code == 201, uploaded.text

    built = api.post("/api/v1/risks/register", headers=owner["headers"])
    assert built.status_code == 200, built.text
    listed = api.get("/api/v1/risks", headers=owner["headers"]).json()
    codes = {item["code"] for item in listed}
    assert "contract_expired" in codes, listed
    assert "open_audit_finding" in codes, listed
    finding = [item for item in listed if item["code"] == "open_audit_finding"][0]
    assert "no closure" in finding["rationale"]


@pytest.mark.integration
@requires_db
def test_coverage_warnings_are_separated_from_risks_in_the_api(
    api: TestClient, register_org, db: Session, tmp_path: pathlib.Path
) -> None:
    """A document the register cannot read is reported apart from the risks it found."""
    owner = register_org()
    upload(api, owner["headers"], CORPUS / "contract-alnoor-logistics-2025.pdf")
    # A document that states nothing the rules can read. Written here rather than borrowed
    # from the corpus, because the corpus documents all yield facts now that the Arabic
    # pass exists and the scan is OCR'd in this environment.
    blank = tmp_path / "neutral-memo.txt"
    blank.write_text(
        "Internal memo. The warehouse was repainted in the spring. "
        "Nothing in this note states a figure, a date or a position.",
        encoding="utf-8",
    )
    with blank.open("rb") as handle:
        uploaded = api.post(
            "/api/v1/documents",
            headers=owner["headers"],
            files={"file": ("neutral-memo.txt", handle, "text/plain")},
            data={"document_type": "other"},
        )
    assert uploaded.status_code == 201, uploaded.text
    built = api.post("/api/v1/risks/register", headers=owner["headers"]).json()
    assert built["coverage"] >= 1, built
    assert built["risks"] == built["items"] - built["coverage"]

    coverage = api.get("/api/v1/risks?nature=coverage", headers=owner["headers"]).json()
    risks = api.get("/api/v1/risks?nature=risk", headers=owner["headers"]).json()
    assert coverage and all(row["nature"] == "coverage" for row in coverage)
    assert risks and all(row["nature"] == "risk" for row in risks)
    assert {row["id"] for row in coverage}.isdisjoint({row["id"] for row in risks})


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


@pytest.mark.integration
@requires_db
def test_the_prose_judge_fires_on_two_documents_that_disagree_about_delivery(
    api: TestClient, register_org, db: Session
) -> None:
    """The path end to end, on documents written to exercise it.

    These two corpus files were written for this test: one supplier report saying deliveries
    arrived late, one supplier letter saying they arrived on time. They are not evidence that
    real documents produce prose contradictions; they are evidence that the path fires when
    two documents do.
    """
    owner = register_org()
    fixtures = CORPUS.parent / "fixtures"
    for name in (
        "supplier-report-horizon-status-q4-2025.txt",
        "supplier-response-horizon-q4-2025.txt",
    ):
        with (fixtures / name).open("rb") as handle:
            uploaded = api.post(
                "/api/v1/documents",
                headers=owner["headers"],
                files={"file": (name, handle, "text/plain")},
                data={"document_type": "supplier_report"},
            )
        assert uploaded.status_code == 201, uploaded.text

    built = api.post("/api/v1/risks/register", headers=owner["headers"])
    assert built.status_code == 200, built.text
    listed = api.get("/api/v1/risks", headers=owner["headers"]).json()
    prose = [item for item in listed if item["code"] == "contradictory_prose"]
    assert len(prose) == 1, listed
    assert "Horizon Packaging" in prose[0]["title"]
    assert len(prose[0]["evidence"]) >= 1, prose
    quotes = " ".join(entry["quote"] for entry in prose[0]["evidence"])
    assert "late" in quotes and "on time" in quotes
    assert prose[0]["nature"] == "risk"
