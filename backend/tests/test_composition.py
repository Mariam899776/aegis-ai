"""The answer says so when the evidence disagrees with itself.

Every sentence in the answer that prompted this was true and the paragraph was misleading.
These tests pin the composition rule that fixes it: a disagreement between documents is
stated at the front of the answer, and evidence that agrees is left alone.
"""

from __future__ import annotations

import pytest

from app.services.agent.composition import (
    clean_claim_text,
    compose_answer,
    disagreement_notice,
    supports_question,
)

pytestmark = pytest.mark.unit


def claim(text: str, title: str) -> dict:
    return {"text": text, "quote": text, "document_title": title, "valid": True}


def test_two_documents_stating_different_rates_produce_a_notice() -> None:
    claims = [
        claim("The penalty is 2% of the monthly value.", "Contract NW-C-2025-014"),
        claim("The penalty applied was 1.5% of the monthly value.", "Audit report Q4"),
    ]
    notice = disagreement_notice(claims)
    assert notice is not None
    assert "2% (Contract NW-C-2025-014)" in notice
    assert "1.5% (Audit report Q4)" in notice
    assert "register reports the contradiction" in notice


def test_the_notice_comes_first_and_the_answer_is_one_sentence() -> None:
    claims = [
        claim("The penalty is 2%.", "Contract A"),
        claim("The penalty applied was 1.5%.", "Audit B"),
    ]
    answer = compose_answer(claims)
    assert answer is not None
    assert answer.startswith("The documents disagree on the rate:")
    # The prose stops at the notice. Appending the top sentence picked a side the evidence
    # does not pick, which is the defect this test exists to stop coming back.
    assert answer == disagreement_notice(claims)
    assert "The penalty is 2%" not in answer
    assert "The penalty applied was 1.5%" not in answer


def test_a_figure_question_does_not_accept_a_definition_as_its_evidence() -> None:
    """The third card on the chat page quoted a definition of a late delivery, not a rate."""
    definition = (
        "A late delivery is any consignment arriving more than two hours after the end of "
        "its delivery window."
    )
    rate = (
        "The penalty for late delivery is 2% of the monthly contract value for each full "
        "week of delay."
    )
    assert supports_question(rate, "amount") is True
    assert supports_question(definition, "amount") is False
    # Only figure questions are filtered; nothing else is judged here.
    assert supports_question(definition, "general") is True
    assert supports_question(definition, "reason") is True


def test_a_heading_glued_to_a_claim_is_not_part_of_the_answer() -> None:
    assert (
        clean_claim_text("4.2 Delivery penalties The penalty for late delivery is 1.5%.")
        == "The penalty for late delivery is 1.5%."
    )


def test_evidence_that_agrees_is_left_alone() -> None:
    claims = [
        claim("The penalty is 2%.", "Contract A"),
        claim("A 2% penalty applies.", "Contract B"),
    ]
    assert disagreement_notice(claims) is None
    assert compose_answer(claims) == "The penalty is 2%."


def test_one_document_contradicting_itself_is_not_a_disagreement_between_sources() -> None:
    """That is a document problem the register reports, not two sources disagreeing."""
    claims = [
        claim("The penalty is 2%.", "Contract A"),
        claim("The penalty is 1.5%.", "Contract A"),
    ]
    assert disagreement_notice(claims) is None


def test_amounts_in_different_currencies_are_not_a_disagreement() -> None:
    claims = [
        claim("The total value is EGP 4,850,000.", "Contract A"),
        claim("The total value is USD 300,000.", "Contract B"),
    ]
    assert disagreement_notice(claims) is None
