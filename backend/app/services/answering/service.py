"""Answering: retrieve, compose, validate, persist, or abstain.

The order matters. Composition never sees a chunk that retrieval did not return
for this principal, validation never trusts the composer, and an answer with no
surviving claim is stored as an abstention rather than as an answer with weak
evidence.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import NotFoundError
from app.db.models import Chunk, Claim, Conversation, Message
from app.services import audit
from app.services.answering.composer import Composer, ExtractiveComposer
from app.services.answering.validator import CitationValidator, ValidationOutcome
from app.services.retrieval.service import RetrievalService
from app.services.tenancy.service import Principal


@dataclass
class Answer:
    message: Message
    claims: list[Claim]
    rejected: list[ValidationOutcome] = field(default_factory=list)


class AnswerService:
    def __init__(
        self,
        session: Session,
        settings: Settings,
        *,
        retrieval: RetrievalService | None = None,
        composer: Composer | None = None,
        validator: CitationValidator | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.retrieval = retrieval or RetrievalService(session, settings)
        self.composer = composer or ExtractiveComposer(min_coverage=settings.answer_min_coverage)
        self.validator = validator or CitationValidator(session)

    # -- conversations -------------------------------------------------------

    def create_conversation(self, principal: Principal, title: str) -> Conversation:
        conversation = Conversation(
            organization_id=principal.organization_id,
            user_id=principal.user_id,
            title=title[:300],
        )
        self.session.add(conversation)
        self.session.commit()
        return conversation

    def get_conversation(self, principal: Principal, conversation_id: uuid.UUID) -> Conversation:
        conversation = self.session.execute(
            select(Conversation).where(
                Conversation.organization_id == principal.organization_id,
                Conversation.id == conversation_id,
                Conversation.user_id == principal.user_id,
            )
        ).scalar_one_or_none()
        if conversation is None:
            raise NotFoundError("Conversation not found.")
        return conversation

    # -- answering -----------------------------------------------------------

    def ask(self, principal: Principal, conversation_id: uuid.UUID, question: str) -> Answer:
        conversation = self.get_conversation(principal, conversation_id)
        started = time.perf_counter()

        self.session.add(
            Message(
                organization_id=principal.organization_id,
                conversation_id=conversation.id,
                role="user",
                content=question,
                status="asked",
                retrieval={},
            )
        )
        self.session.flush()

        result = self.retrieval.search(
            principal, question, top_k=self.settings.retrieval_top_k_dense
        )

        chunk_rows: dict[uuid.UUID, Chunk] = {}
        if result.chunks:
            rows = self.session.execute(
                select(Chunk).where(
                    Chunk.organization_id == principal.organization_id,
                    Chunk.id.in_([chunk.chunk_id for chunk in result.chunks]),
                )
            ).scalars()
            chunk_rows = {row.id: row for row in rows}

        abstention: str | None = None
        outcomes: list[ValidationOutcome] = []
        accepted: list[ValidationOutcome] = []
        composition = None

        if not result.answerable:
            abstention = result.reason or "no_evidence"
        else:
            composition = self.composer.compose(
                question, result.chunks, limit=self.settings.answer_max_claims
            )
            if not composition.claims:
                abstention = "insufficient_support"
            else:
                outcomes = self.validator.validate(composition.claims, retrieved_chunks=chunk_rows)
                accepted = [outcome for outcome in outcomes if outcome.valid]
                if not accepted:
                    abstention = "unsupported_claims"

        answer_text = (
            " ".join(outcome.claim.text for outcome in accepted)
            if abstention is None
            else self._abstention_text(abstention)
        )

        message = Message(
            organization_id=principal.organization_id,
            conversation_id=conversation.id,
            role="assistant",
            content=answer_text,
            status="answered" if abstention is None else "abstained",
            abstention_reason=abstention,
            retrieval={
                "query": question,
                "candidates": result.candidates,
                "top_score": result.top_score,
                "strategy": result.strategy,
                "embedding_model": result.embedding_model,
                "retrieval_ms": result.duration_ms,
                "answer_ms": round((time.perf_counter() - started) * 1000, 1),
                "claims_proposed": len(composition.claims) if composition else 0,
                "claims_rejected": len(outcomes) - len(accepted),
                "best_coverage": composition.best_coverage if composition else 0.0,
            },
        )
        self.session.add(message)
        self.session.flush()

        stored: list[Claim] = []
        for ordinal, outcome in enumerate(outcomes):
            claim = Claim(
                organization_id=principal.organization_id,
                message_id=message.id,
                ordinal=ordinal,
                text=outcome.claim.text,
                quote=outcome.claim.quote,
                chunk_id=outcome.claim.chunk_id,
                document_id=outcome.claim.document_id,
                page=outcome.claim.page,
                page_to=outcome.claim.page_to,
                section_path=outcome.claim.section_path,
                score=outcome.claim.score,
                validated=outcome.valid,
                invalid_reason=outcome.reason,
            )
            self.session.add(claim)
            stored.append(claim)
        self.session.flush()

        audit.record(
            self.session,
            action="chat.answer",
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            resource_type="conversation",
            resource_id=conversation.id,
            request_id=principal.request_id,
            details={
                "status": message.status,
                "abstention_reason": abstention,
                "citations": len(accepted),
                "rejected": len(outcomes) - len(accepted),
            },
        )
        self.session.commit()

        for claim in stored:
            self.session.refresh(claim)
        return Answer(message=message, claims=stored, rejected=outcomes)

    def stream(
        self, principal: Principal, conversation_id: uuid.UUID, question: str
    ) -> Iterator[dict[str, Any]]:
        """Yield the answer as events.

        The work is synchronous, so the events arrive as the steps finish rather
        than on a timer. Nothing here waits to look like streaming.
        """
        yield {"type": "started", "conversation_id": str(conversation_id)}
        answer = self.ask(principal, conversation_id, question)
        message = answer.message
        yield {
            "type": "retrieval",
            "candidates": message.retrieval.get("candidates", 0),
            "top_score": message.retrieval.get("top_score"),
            "strategy": message.retrieval.get("strategy"),
            "duration_ms": message.retrieval.get("retrieval_ms"),
        }
        for claim in answer.claims:
            if not claim.validated:
                continue
            yield {
                "type": "claim",
                "claim_id": str(claim.id),
                "text": claim.text,
                "quote": claim.quote,
                "document_id": str(claim.document_id),
                "chunk_id": str(claim.chunk_id),
                "page": claim.page,
                "page_to": claim.page_to,
                "section_path": claim.section_path,
            }
        yield {
            "type": "done",
            "message_id": str(message.id),
            "status": message.status,
            "abstention_reason": message.abstention_reason,
            "answer": message.content,
            "citations": sum(1 for claim in answer.claims if claim.validated),
            "rejected": sum(1 for claim in answer.claims if not claim.validated),
            "metrics": message.retrieval,
        }

    @staticmethod
    def _abstention_text(reason: str) -> str:
        return {
            "no_documents_readable": "I cannot answer that: no documents are readable to you.",
            "no_indexed_content": "I cannot answer that: nothing has been indexed yet.",
            "no_match": "I cannot answer that from the documents I can see.",
            "below_threshold": (
                "I cannot answer that from the documents I can see: the closest passages are not "
                "close enough to the question."
            ),
            "insufficient_support": (
                "I cannot answer that from the documents I can see: no passage in them "
                "addresses it."
            ),
            "unsupported_claims": (
                "I found related passages, but none of them supported a claim I could cite, "
                "so I am not answering."
            ),
        }.get(reason, "I cannot answer that from the documents I can see.")
