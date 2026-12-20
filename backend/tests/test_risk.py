"""Facts and contradictions: what is detected, and what is deliberately not.

Every negative test here is as important as the positive one. A contradiction engine
that flags everything is worse than one that flags nothing, because a reviewer stops
reading either way.
"""

from __future__ import annotations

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
