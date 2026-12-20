"""Agent runs: start one, read its trace, approve a paused step.

The trace is the product here. A run that answered and a run that abstained are
both readable as a sequence of decisions with timings, which is what makes the
milestone's acceptance criterion - every run reproducible from its trace - a
property of the API rather than a claim in a document.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_permissions
from app.core.errors import NotFoundError
from app.db.models import AgentRun
from app.schemas.agent import ResumeIn, RunDetail, RunIn, RunOut
from app.services.agent.runner import AgentRunner
from app.services.tenancy.service import Principal

router = APIRouter(prefix="/agent", tags=["agent"])


def _detail(run: AgentRun) -> RunDetail:
    return RunDetail(
        id=run.id,
        question=run.question,
        status=run.status.value,
        intent=run.intent,
        retries=run.retries,
        latency_ms=run.latency_ms,
        abstention_reason=run.abstention_reason,
        answer_text=run.answer_text,
        claims=list(run.claims or []),
        plan=list(run.plan or []),
        risk=dict(run.risk or {}),
        trace=list(run.trace or []),
        error=run.error,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


def _runner(request: Request, session: Session) -> AgentRunner:
    settings = request.app.state.settings
    return AgentRunner(session, settings, context=request.app.state.agent_context_factory(settings))


@router.post("/runs", response_model=RunDetail, status_code=201)
def start_run(
    payload: RunIn,
    request: Request,
    principal: Principal = Depends(require_permissions("chat:use")),
    session: Session = Depends(get_session),
) -> RunDetail:
    run = _runner(request, session).start(
        principal, payload.question, conversation_id=payload.conversation_id
    )
    return _detail(run)


@router.get("/runs", response_model=list[RunOut])
def list_runs(
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require_permissions("chat:use")),
    session: Session = Depends(get_session),
) -> list[RunOut]:
    statement = (
        select(AgentRun)
        .where(AgentRun.organization_id == principal.organization_id)
        .order_by(AgentRun.created_at.desc())
        .limit(limit)
    )
    if status:
        statement = statement.where(AgentRun.status == status)
    runs = session.execute(statement).scalars().all()
    return [RunOut.model_validate(run) for run in runs]


@router.get("/runs/{run_id}", response_model=RunDetail)
def get_run(
    run_id: uuid.UUID,
    principal: Principal = Depends(require_permissions("chat:use")),
    session: Session = Depends(get_session),
) -> RunDetail:
    run = session.get(AgentRun, run_id)
    if run is None or run.organization_id != principal.organization_id:
        raise NotFoundError("No such run.")
    return _detail(run)


@router.post("/runs/{run_id}/resume", response_model=RunDetail)
def resume_run(
    run_id: uuid.UUID,
    payload: ResumeIn,
    request: Request,
    principal: Principal = Depends(require_permissions("chat:use")),
    session: Session = Depends(get_session),
) -> RunDetail:
    run = _runner(request, session).resume(principal, run_id, approved=payload.approved)
    return _detail(run)
