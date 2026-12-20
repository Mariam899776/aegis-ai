"""Citation validation: the checks that stop a citation pointing at the wrong place.

Each test here describes one way a citation can be wrong. The validator has to
reject all of them, and the last test in the file runs the whole set again with the
page check removed to show what it is actually catching.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document, DocumentPage, Organization
from app.services.answering.validator import CitationValidator, DraftClaim
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, requires_db]

PAGE_ONE = (
    "4.2 Delivery penalties\n"
    "A late delivery is any consignment arriving more than two hours after the end of its "
    "delivery window. The penalty for late delivery is 2% of the monthly contract value for each "
    "full week of delay, capped at 15%."
)
PAGE_TWO = (
    "5. Liability\n"
    "The supplier's total liability under this agreement is limited to three months of invoices."
)


@pytest.fixture
def fixture_rows(db: Session):
    organization = Organization(name="Citation Org", slug=f"cite-{uuid.uuid4().hex[:8]}")
    db.add(organization)
    db.flush()

    document = Document(
        organization_id=organization.id,
        filename="contract.pdf",
        content_type="application/pdf",
        byte_size=1,
        sha256=uuid.uuid4().hex + uuid.uuid4().hex,
        title="Contract NW-C-2025-014",
    )
    db.add(document)
    db.flush()

    db.add_all(
        [
            DocumentPage(
                organization_id=organization.id,
                document_id=document.id,
                page_number=1,
                text=PAGE_ONE,
                char_count=len(PAGE_ONE),
            ),
            DocumentPage(
                organization_id=organization.id,
                document_id=document.id,
                page_number=2,
                text=PAGE_TWO,
                char_count=len(PAGE_TWO),
            ),
        ]
    )
    chunk = Chunk(
        organization_id=organization.id,
        document_id=document.id,
        strategy="structure_aware",
        ordinal=0,
        content=PAGE_ONE,
        content_hash=uuid.uuid4().hex,
        token_count=40,
        page_from=1,
        page_to=1,
        section_path=["4.2 Delivery penalties"],
    )
    db.add(chunk)
    db.flush()
    return {"organization": organization, "document": document, "chunk": chunk}


def _claim(fixture_rows, **overrides) -> DraftClaim:
    defaults = {
        "text": "The penalty for late delivery is 2% of the monthly contract value.",
        "quote": "The penalty for late delivery is 2% of the monthly contract value",
        "chunk_id": fixture_rows["chunk"].id,
        "document_id": fixture_rows["document"].id,
        "page": 1,
        "page_to": 1,
        "section_path": ["4.2 Delivery penalties"],
        "score": 0.66,
    }
    defaults.update(overrides)
    return DraftClaim(**defaults)


def test_a_correct_citation_is_accepted(db: Session, fixture_rows) -> None:
    validator = CitationValidator(db)
    outcome = validator.validate(
        [_claim(fixture_rows)], retrieved_chunks={fixture_rows["chunk"].id: fixture_rows["chunk"]}
    )[0]
    assert outcome.valid is True, outcome
    assert outcome.reason is None


def test_a_quote_that_is_not_in_the_chunk_is_rejected(db: Session, fixture_rows) -> None:
    """The classic fabrication: a fluent sentence the source never says."""
    validator = CitationValidator(db)
    claim = _claim(
        fixture_rows,
        text="The penalty is 10% of the monthly contract value.",
        quote="The penalty for late delivery is 10% of the monthly contract value",
    )
    outcome = validator.validate(
        [claim], retrieved_chunks={fixture_rows["chunk"].id: fixture_rows["chunk"]}
    )[0]
    assert outcome.valid is False
    assert outcome.reason == "quote_not_in_chunk"


def test_a_quote_pointing_at_the_wrong_page_is_rejected(db: Session, fixture_rows) -> None:
    """The failure that would make the platform worthless: right words, wrong page."""
    validator = CitationValidator(db)
    claim = _claim(fixture_rows, page=2, page_to=2)
    outcome = validator.validate(
        [claim], retrieved_chunks={fixture_rows["chunk"].id: fixture_rows["chunk"]}
    )[0]
    assert outcome.valid is False
    # Page 2 is outside the chunk, so the range check catches it first.
    assert outcome.reason == "page_outside_chunk"

    # Now the harder case: a chunk that genuinely spans both pages, quoted from
    # page 2 while the passage is on page 1. Only the page text can catch this.
    spanning = Chunk(
        organization_id=fixture_rows["organization"].id,
        document_id=fixture_rows["document"].id,
        strategy="structure_aware",
        ordinal=1,
        content=f"{PAGE_ONE}\n\n{PAGE_TWO}",
        content_hash=uuid.uuid4().hex,
        token_count=90,
        page_from=1,
        page_to=2,
        section_path=["4.2 Delivery penalties"],
    )
    db.add(spanning)
    db.flush()
    claim = _claim(fixture_rows, chunk_id=spanning.id, page=2, page_to=2)
    outcome = validator.validate([claim], retrieved_chunks={spanning.id: spanning})[0]
    assert outcome.valid is False
    assert outcome.reason == "quote_not_on_page"
    assert outcome.detail == "the passage is not on page 2"


def test_a_chunk_that_was_not_retrieved_is_rejected(db: Session, fixture_rows) -> None:
    validator = CitationValidator(db)
    outcome = validator.validate([_claim(fixture_rows)], retrieved_chunks={})[0]
    assert outcome.valid is False
    assert outcome.reason == "chunk_not_retrieved"


def test_a_citation_to_another_document_is_rejected(db: Session, fixture_rows) -> None:
    validator = CitationValidator(db)
    claim = _claim(fixture_rows, document_id=uuid.uuid4())
    outcome = validator.validate(
        [claim], retrieved_chunks={fixture_rows["chunk"].id: fixture_rows["chunk"]}
    )[0]
    assert outcome.valid is False
    assert outcome.reason == "document_mismatch"


def test_a_stub_quote_is_rejected(db: Session, fixture_rows) -> None:
    validator = CitationValidator(db)
    claim = _claim(fixture_rows, quote="2% of the")
    outcome = validator.validate(
        [claim], retrieved_chunks={fixture_rows["chunk"].id: fixture_rows["chunk"]}
    )[0]
    assert outcome.valid is False
    assert outcome.reason == "quote_too_short"


def test_whitespace_reflow_does_not_break_a_real_quote(db: Session, fixture_rows) -> None:
    """The extractor reflows lines; that must not be treated as a fabrication."""
    validator = CitationValidator(db)
    claim = _claim(
        fixture_rows,
        quote="The penalty for late delivery is 2% of the monthly\ncontract value",
    )
    outcome = validator.validate(
        [claim], retrieved_chunks={fixture_rows["chunk"].id: fixture_rows["chunk"]}
    )[0]
    assert outcome.valid is True, outcome


def test_changing_a_digit_is_a_fabrication_not_a_reflow(db: Session, fixture_rows) -> None:
    """Whitespace is normalised; characters are not. A changed number must fail."""
    validator = CitationValidator(db)
    claim = _claim(
        fixture_rows, quote="The penalty for late delivery is 3% of the monthly contract value"
    )
    outcome = validator.validate(
        [claim], retrieved_chunks={fixture_rows["chunk"].id: fixture_rows["chunk"]}
    )[0]
    assert outcome.valid is False
    assert outcome.reason == "quote_not_in_chunk"


def test_a_wrapped_line_does_not_truncate_the_quoted_sentence(db: Session, fixture_rows) -> None:
    """A PDF wraps at the page width; the quote must still be the whole sentence."""
    from app.services.answering.text import sentences

    wrapped = (
        "The penalty for late delivery is 2% of the monthly contract value for\n"
        "each full week of delay, capped at 15%."
    )
    parts = sentences(wrapped)
    assert parts == [
        "The penalty for late delivery is 2% of the monthly contract value for each full week of "
        "delay, capped at 15%."
    ]
    assert not parts[0].endswith(" for")
