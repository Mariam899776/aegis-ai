"""Citation validation.

A citation is only accepted when all of these hold against stored data:

1. the chunk it points at was actually retrieved for this question;
2. the chunk belongs to the document the claim names;
3. the quote appears verbatim in the chunk's text;
4. the claimed page is inside the chunk's page range;
5. the quote appears verbatim in that page's stored text.

Rule 5 is the one that catches a citation pointing at the wrong page: the page
text is read from ``document_pages``, which the ingestion pipeline wrote from the
document itself, so the page number cannot be argued with.

Every rejection carries a reason code, and the reason is stored with the claim, so
a rejected citation is visible rather than silently dropped.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Chunk, DocumentPage
from app.services.answering.text import normalise

MIN_QUOTE_CHARS = 20


@dataclass
class DraftClaim:
    """A claim before validation: what the answer says, and what it rests on."""

    text: str
    quote: str
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    page: int
    page_to: int
    section_path: list[str] = field(default_factory=list)
    score: float = 0.0


@dataclass
class ValidationOutcome:
    claim: DraftClaim
    valid: bool
    reason: str | None = None
    detail: str | None = None


class CitationValidator:
    def __init__(self, session: Session) -> None:
        self.session = session

    def _page_texts(self, claims: list[DraftClaim]) -> dict[tuple[uuid.UUID, int], str]:
        wanted = {(claim.document_id, claim.page) for claim in claims}
        if not wanted:
            return {}
        documents = {document_id for document_id, _ in wanted}
        rows = self.session.execute(
            select(DocumentPage.document_id, DocumentPage.page_number, DocumentPage.text).where(
                DocumentPage.document_id.in_(documents)
            )
        ).all()
        return {
            (document_id, page_number): text
            for document_id, page_number, text in rows
            if (document_id, page_number) in wanted
        }

    def validate(
        self,
        claims: list[DraftClaim],
        *,
        retrieved_chunks: dict[uuid.UUID, Chunk],
    ) -> list[ValidationOutcome]:
        page_texts = self._page_texts(claims)
        outcomes: list[ValidationOutcome] = []
        for claim in claims:
            outcomes.append(self._validate_one(claim, retrieved_chunks, page_texts))
        return outcomes

    def _validate_one(
        self,
        claim: DraftClaim,
        retrieved_chunks: dict[uuid.UUID, Chunk],
        page_texts: dict[tuple[uuid.UUID, int], str],
    ) -> ValidationOutcome:
        chunk = retrieved_chunks.get(claim.chunk_id)
        if chunk is None:
            return ValidationOutcome(claim, False, "chunk_not_retrieved")

        if chunk.document_id != claim.document_id:
            return ValidationOutcome(claim, False, "document_mismatch")

        quote = normalise(claim.quote)
        if len(quote) < MIN_QUOTE_CHARS:
            return ValidationOutcome(claim, False, "quote_too_short")

        if quote not in normalise(chunk.content):
            return ValidationOutcome(claim, False, "quote_not_in_chunk")

        if not (chunk.page_from <= claim.page <= chunk.page_to):
            return ValidationOutcome(
                claim,
                False,
                "page_outside_chunk",
                f"chunk covers pages {chunk.page_from}-{chunk.page_to}",
            )

        page_text = page_texts.get((claim.document_id, claim.page))
        if page_text is None:
            return ValidationOutcome(claim, False, "page_not_found")
        if quote not in normalise(page_text):
            return ValidationOutcome(
                claim,
                False,
                "quote_not_on_page",
                f"the passage is not on page {claim.page}",
            )

        return ValidationOutcome(claim, True)
