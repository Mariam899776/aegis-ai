"""Chat: conversations, answers and the citations they carry.

The answer stream is server-sent events. Each event is a fact the client can use
as it arrives: the retrieval summary, then one event per validated claim, then the
final message. A claim that failed validation is never streamed as a citation; the
count of rejected claims is in the closing event so the client can say so.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Iterator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_permissions
from app.core.errors import NotFoundError
from app.db.models import Claim, Conversation, Document, DocumentPage, Message
from app.schemas.chat import (
    AskIn,
    ClaimOut,
    ConversationCreate,
    ConversationDetail,
    ConversationOut,
    EvidenceOut,
    MessageOut,
)
from app.services.answering.service import AnswerService
from app.services.tenancy.service import Principal

router = APIRouter(tags=["chat"])


def get_answers(request: Request, session: Session = Depends(get_session)) -> AnswerService:
    return AnswerService(session, request.app.state.settings)


def _claim_out(claim: Claim) -> ClaimOut:
    return ClaimOut(
        id=claim.id,
        ordinal=claim.ordinal,
        text=claim.text,
        quote=claim.quote,
        document_id=claim.document_id,
        chunk_id=claim.chunk_id,
        page=claim.page,
        page_to=claim.page_to,
        section_path=list(claim.section_path or []),
        score=claim.score,
        validated=claim.validated,
        invalid_reason=claim.invalid_reason,
    )


@router.post(
    "/chat/conversations",
    response_model=ConversationOut,
    status_code=201,
    summary="Start a conversation",
)
def create_conversation(
    payload: ConversationCreate,
    answers: AnswerService = Depends(get_answers),
    principal: Principal = Depends(require_permissions("documents:read")),
) -> ConversationOut:
    conversation = answers.create_conversation(principal, payload.title)
    return ConversationOut(
        id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        message_count=0,
    )


@router.get(
    "/chat/conversations", response_model=list[ConversationOut], summary="List conversations"
)
def list_conversations(
    session: Session = Depends(get_session),
    principal: Principal = Depends(require_permissions("documents:read")),
) -> list[ConversationOut]:
    rows = session.execute(
        select(Conversation, func.count(Message.id))
        .outerjoin(Message, Message.conversation_id == Conversation.id)
        .where(
            Conversation.organization_id == principal.organization_id,
            Conversation.user_id == principal.user_id,
        )
        .group_by(Conversation.id)
        .order_by(Conversation.updated_at.desc())
    ).all()
    return [
        ConversationOut(
            id=conversation.id,
            title=conversation.title,
            created_at=conversation.created_at,
            message_count=count,
        )
        for conversation, count in rows
    ]


@router.get(
    "/chat/conversations/{conversation_id}",
    response_model=ConversationDetail,
    summary="One conversation with its messages and citations",
)
def get_conversation(
    conversation_id: uuid.UUID,
    session: Session = Depends(get_session),
    answers: AnswerService = Depends(get_answers),
    principal: Principal = Depends(require_permissions("documents:read")),
) -> ConversationDetail:
    conversation = answers.get_conversation(principal, conversation_id)
    messages = session.execute(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at, Message.id)
    ).scalars()
    detail = ConversationDetail(
        id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        message_count=0,
    )
    for message in messages:
        claims = session.execute(
            select(Claim).where(Claim.message_id == message.id).order_by(Claim.ordinal)
        ).scalars()
        detail.messages.append(
            MessageOut(
                id=message.id,
                role=message.role,
                content=message.content,
                status=message.status,
                abstention_reason=message.abstention_reason,
                retrieval=message.retrieval or {},
                created_at=message.created_at,
                claims=[_claim_out(claim) for claim in claims],
            )
        )
    detail.message_count = len(detail.messages)
    return detail


@router.post(
    "/chat/conversations/{conversation_id}/messages",
    summary="Ask a question and stream the answer with its citations",
    response_class=StreamingResponse,
)
def ask(
    conversation_id: uuid.UUID,
    payload: AskIn,
    answers: AnswerService = Depends(get_answers),
    principal: Principal = Depends(require_permissions("documents:read")),
) -> StreamingResponse:
    # Resolve the conversation before streaming: a 404 must be a 404, not an
    # error event inside a 200 response.
    answers.get_conversation(principal, conversation_id)

    def events() -> Iterator[bytes]:
        for event in answers.stream(principal, conversation_id, payload.question):
            yield f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode()

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/evidence/{claim_id}",
    response_model=EvidenceOut,
    summary="The passage a citation rests on, in its page",
)
def evidence(
    claim_id: uuid.UUID,
    session: Session = Depends(get_session),
    principal: Principal = Depends(require_permissions("documents:read")),
) -> EvidenceOut:
    claim = session.execute(
        select(Claim).where(
            Claim.organization_id == principal.organization_id, Claim.id == claim_id
        )
    ).scalar_one_or_none()
    if claim is None:
        raise NotFoundError("Citation not found.")

    document = session.execute(
        select(Document).where(
            Document.organization_id == principal.organization_id, Document.id == claim.document_id
        )
    ).scalar_one_or_none()
    if document is None:
        raise NotFoundError("Citation not found.")

    page = session.execute(
        select(DocumentPage).where(
            DocumentPage.document_id == claim.document_id,
            DocumentPage.page_number == claim.page,
        )
    ).scalar_one_or_none()
    page_text = page.text if page else ""

    from app.db.models import Chunk

    chunk = session.execute(
        select(Chunk).where(
            Chunk.organization_id == principal.organization_id, Chunk.id == claim.chunk_id
        )
    ).scalar_one_or_none()

    start, end = _locate(claim.quote, page_text)
    return EvidenceOut(
        claim_id=claim.id,
        document_id=document.id,
        document_title=document.title or document.filename,
        page=claim.page,
        page_to=claim.page_to,
        section_path=list(claim.section_path or []),
        quote=claim.quote,
        start=start,
        end=end,
        page_text=page_text,
        chunk_text=chunk.content if chunk else "",
        validated=claim.validated,
        invalid_reason=claim.invalid_reason,
    )


def _locate(quote: str, page_text: str) -> tuple[int, int]:
    """Character offsets of a quote in a page, tolerating reflowed whitespace."""
    words = quote.split()
    if not words:
        return (0, 0)
    pattern = re.compile(r"\s+".join(re.escape(word) for word in words))
    match = pattern.search(page_text)
    if match is None:
        return (-1, -1)
    return (match.start(), match.end())
