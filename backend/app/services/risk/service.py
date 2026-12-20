"""The risk register over stored documents: build, list, review.

Building is idempotent by key. Recomputing refreshes the score and the evidence and
leaves the review alone: a reviewer's decision must not be reset by a nightly rebuild,
which is the difference between a register and a report.

Reviewing is the only place a risk leaves ``open``, and every transition is written to
the audit log with the person who made it. The transitions are stated rather than
implied: open -> reviewing -> accepted | dismissed | mitigated, and a dismissed risk can
be reopened by a reviewer who disagrees with the dismissal.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import BadRequestError, NotFoundError
from app.db.models import Chunk, Document, RiskItem
from app.db.models.enums import RiskStatus
from app.services import audit
from app.services.risk.contradictions import Contradiction, find_contradictions
from app.services.risk.facts import (
    SUBJECT_PATTERNS,
    UNRESOLVED_CAUSE,
    audit_finding,
    equipment_mentions,
    extract_facts,
    organisation,
    phrase_evidence,
    prose_claims,
)
from app.services.risk.facts_ar import extract_arabic_facts, has_arabic
from app.services.risk.nli import ProseJudge, default_judge
from app.services.risk.parties import read_direction
from app.services.risk.register import DocumentFacts, Register, build_register
from app.services.tenancy.service import Principal

#: Which transition each action allows. Stated once so the API cannot invent one.
TRANSITIONS: dict[str, dict[RiskStatus, RiskStatus]] = {
    "start_review": {RiskStatus.OPEN: RiskStatus.REVIEWING},
    "accept": {RiskStatus.OPEN: RiskStatus.ACCEPTED, RiskStatus.REVIEWING: RiskStatus.ACCEPTED},
    "dismiss": {RiskStatus.OPEN: RiskStatus.DISMISSED, RiskStatus.REVIEWING: RiskStatus.DISMISSED},
    "mitigate": {
        RiskStatus.OPEN: RiskStatus.MITIGATED,
        RiskStatus.REVIEWING: RiskStatus.MITIGATED,
        RiskStatus.ACCEPTED: RiskStatus.MITIGATED,
    },
    "reopen": {RiskStatus.DISMISSED: RiskStatus.OPEN, RiskStatus.MITIGATED: RiskStatus.OPEN},
}


def phrase_page(chunks: list[Chunk], phrases: tuple[str, ...]) -> int | None:
    """The page of the chunk whose sentence matched a phrase.

    ``phrase_evidence`` returns the sentence, not its page. Rather than guess page 1,
    the sentence is located again in the chunks, each of which knows its own page.
    """
    for chunk in chunks:
        found, _ = phrase_evidence(chunk.content, phrases)
        if found:
            return chunk.page_from
    return None


def _ocr_pages(value: object) -> int:
    """How many pages were OCR'd, from whatever the ingestion layer recorded.

    The stored value is a count in some documents and a list of page numbers in others, and
    an int() on the list raised, which took the whole register down for any organization
    with one scanned document. Found by a test that uploads a scan, not by a unit test that
    hands over a tidy integer.
    """
    if value is None:
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, list | tuple | set):
        return len(value)
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return 0


@dataclass
class BuildResult:
    register: Register
    created: int
    updated: int


class RiskService:
    def __init__(
        self, session: Session, settings: Settings, *, judge: ProseJudge | None = None
    ) -> None:
        self.session = session
        self.settings = settings
        # The lexical judge unless a model is configured: the default path needs no torch.
        self.judge = judge or default_judge()

    # -- building ------------------------------------------------------------

    def _documents(self, principal: Principal) -> tuple[DocumentFacts, ...]:
        documents = list(
            self.session.execute(
                select(Document).where(
                    Document.organization_id == principal.organization_id,
                    Document.deleted_at.is_(None),
                )
            ).scalars()
        )
        collected: list[DocumentFacts] = []
        for document in documents:
            chunks = list(
                self.session.execute(
                    select(Chunk).where(Chunk.document_id == document.id).order_by(Chunk.ordinal)
                ).scalars()
            )
            text = "\n".join(chunk.content for chunk in chunks)
            reference = None
            for pattern in SUBJECT_PATTERNS:
                match = pattern.search(text)
                if match:
                    reference = match.group(1).strip()
                    break
            # Who the document is from, read from a marker and carried with the fact. A
            # letter that establishes no direction gets no party subject: filing a
            # supplier's figure against whoever is named first is how the wrong party ends
            # up blamed.
            direction = read_direction(text)
            party_subject = direction.sender.name if direction.sender else None
            direction_phrase = direction.sender.phrase if direction.sender else ""
            facts = []
            mentions: dict[str, tuple[int | None, str]] = {}
            for chunk in chunks:
                for tag, sentence in equipment_mentions(chunk.content):
                    mentions.setdefault(tag, (chunk.page_from, sentence))
                for claim in prose_claims(
                    chunk.content,
                    default_subject=party_subject or organisation(text) or reference,
                ):
                    facts.append(
                        type(claim)(
                            **{
                                **claim.__dict__,
                                "document_id": document.id,
                                "chunk_id": chunk.id,
                                "page": chunk.page_from,
                                "document_title": document.title or document.filename,
                            }
                        )
                    )
                value_subject = reference or party_subject
                extracted = list(extract_facts(chunk.content, default_subject=value_subject))
                if has_arabic(chunk.content):
                    # A second pass with Arabic grammar and vocabulary. The English pass
                    # still runs, because a bilingual document mixes both in one page.
                    extracted += extract_arabic_facts(chunk.content, default_subject=value_subject)
                for item in extracted:
                    facts.append(
                        type(item)(
                            **{
                                **item.__dict__,
                                "document_id": document.id,
                                "chunk_id": chunk.id,
                                "page": chunk.page_from,
                                "document_title": document.title or document.filename,
                                "extra": (
                                    {**item.extra, "direction": direction_phrase}
                                    if direction_phrase and item.subject == party_subject
                                    else item.extra
                                ),
                            }
                        )
                    )
            # Overlapping chunks hand the same sentence to the extractor twice, so the same
            # fact arrives with a different chunk id. One statement is one fact.
            seen: set[tuple] = set()
            unique = []
            for fact in facts:
                identity = (fact.attribute, fact.kind, fact.value, fact.quote, fact.page)
                if identity in seen:
                    continue
                seen.add(identity)
                unique.append(fact)
            facts = unique
            extra = document.extra or {}
            document_type = (
                document.document_type.value
                if hasattr(document.document_type, "value")
                else str(document.document_type)
            )
            unresolved, cause_quote = (
                phrase_evidence(text, UNRESOLVED_CAUSE)
                if "incident" in document_type
                else (False, "")
            )
            open_finding, finding_quote, finding_reason = (
                audit_finding(text) if document_type == "audit_report" else (False, "", "")
            )
            collected.append(
                DocumentFacts(
                    document_id=document.id,
                    title=document.title or document.filename,
                    document_type=document_type,
                    page_count=document.page_count or 0,
                    ocr_pages=_ocr_pages(extra.get("ocr_pages")),
                    facts=tuple(facts),
                    equipment=tuple(mentions),
                    equipment_mentions=tuple(
                        (tag, page, sentence) for tag, (page, sentence) in mentions.items()
                    ),
                    unresolved_cause=unresolved,
                    cause_quote=cause_quote,
                    cause_page=phrase_page(chunks, UNRESOLVED_CAUSE) if unresolved else None,
                    open_finding=open_finding,
                    open_finding_quote=finding_quote,
                    open_finding_page=(
                        phrase_page(chunks, (finding_quote,))
                        if open_finding and finding_quote
                        else None
                    ),
                )
            )
        return tuple(collected)

    def build(
        self, principal: Principal, *, today: date | None = None, commit: bool = True
    ) -> BuildResult:
        """Build the register. ``commit=False`` computes it without writing.

        A profile needs the register's findings but must not rewrite it: a read path that
        writes is a read path that changes what a reviewer is looking at.
        """
        documents = self._documents(principal)
        all_facts = [fact for document in documents for fact in document.facts]
        contradictions: list[Contradiction] = find_contradictions(all_facts)
        register = build_register(
            documents, contradictions, today=today or date.today(), judge=self.judge
        )

        existing = {
            row.key: row
            for row in self.session.execute(
                select(RiskItem).where(RiskItem.organization_id == principal.organization_id)
            ).scalars()
        }
        now = datetime.now(timezone.utc)
        created = updated = 0
        for item in register.items:
            evidence = [
                {
                    "document_id": str(entry.document_id) if entry.document_id else None,
                    "document_title": entry.document_title,
                    "page": entry.page,
                    "quote": entry.quote,
                }
                for entry in item.evidence
            ]
            row = existing.get(item.key)
            if row is None:
                self.session.add(
                    RiskItem(
                        organization_id=principal.organization_id,
                        key=item.key,
                        category=item.category,
                        nature=item.nature,
                        code=item.code,
                        subject=item.subject,
                        title=item.title,
                        severity=item.severity,
                        likelihood=item.likelihood,
                        score=item.score,
                        band=item.band,
                        rationale=item.rationale,
                        evidence=evidence,
                        status=RiskStatus.OPEN,
                        first_seen_at=now,
                        last_seen_at=now,
                    )
                )
                created += 1
            else:
                row.nature = item.nature
                row.title = item.title
                row.severity = item.severity
                row.likelihood = item.likelihood
                row.score = item.score
                row.band = item.band
                row.rationale = item.rationale
                row.evidence = evidence
                row.last_seen_at = now
                updated += 1

        if not commit:
            self.session.rollback()
            return BuildResult(register=register, created=0, updated=0)

        audit.record(
            self.session,
            action="risk.register_built",
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            resource_type="risk_register",
            resource_id=principal.organization_id,
            request_id=principal.request_id,
            details={
                "documents": register.documents_seen,
                "documents_without_facts": register.documents_without_facts,
                "items": len(register.items),
                "coverage": sum(1 for item in register.items if item.nature == "coverage"),
                "created": created,
                "updated": updated,
                "bands": register.by_band(),
                "skipped": [entry["code"] for entry in register.skipped],
            },
        )
        self.session.commit()
        return BuildResult(register=register, created=created, updated=updated)

    # -- reading and review --------------------------------------------------

    def list(
        self,
        principal: Principal,
        *,
        status: RiskStatus | None = None,
        band: str | None = None,
        category: str | None = None,
        nature: str | None = None,
    ) -> list[RiskItem]:
        statement = (
            select(RiskItem)
            .where(RiskItem.organization_id == principal.organization_id)
            .order_by(RiskItem.score.desc(), RiskItem.category, RiskItem.key)
        )
        if status is not None:
            statement = statement.where(RiskItem.status == status)
        if band is not None:
            statement = statement.where(RiskItem.band == band)
        if category is not None:
            statement = statement.where(RiskItem.category == category)
        if nature is not None:
            statement = statement.where(RiskItem.nature == nature)
        return list(self.session.execute(statement).scalars())

    def get(self, principal: Principal, risk_id: uuid.UUID) -> RiskItem:
        row = self.session.get(RiskItem, risk_id)
        if row is None or row.organization_id != principal.organization_id:
            raise NotFoundError("No such risk.")
        return row

    def review(
        self,
        principal: Principal,
        risk_id: uuid.UUID,
        *,
        action: str,
        note: str | None = None,
    ) -> RiskItem:
        if action not in TRANSITIONS:
            raise BadRequestError(f"Unknown review action: {action}.")
        row = self.get(principal, risk_id)
        allowed = TRANSITIONS[action]
        target = allowed.get(row.status)
        if target is None:
            raise BadRequestError(
                f"Cannot {action.replace('_', ' ')} a risk that is {row.status.value}."
            )
        previous = row.status
        row.status = target
        row.reviewed_by = principal.user_id
        row.reviewed_at = datetime.now(timezone.utc)
        row.review_note = (note or row.review_note or "")[:2000] or None
        audit.record(
            self.session,
            action="risk.review",
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            resource_type="risk_item",
            resource_id=row.id,
            request_id=principal.request_id,
            details={
                "action": action,
                "from": previous.value,
                "to": target.value,
                "note": row.review_note,
            },
        )
        self.session.commit()
        self.session.refresh(row)
        return row
