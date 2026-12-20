"""The risk register: build it, read it, review it.

Building is a POST because it writes; it is idempotent by key, so calling it twice
updates rather than duplicates. Reading returns what was built, including the bands and
the rules that found nothing, because a register that shows only its findings invites
the reader to believe there is nothing else.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_permissions
from app.db.models import RiskItem
from app.db.models.enums import RiskStatus
from app.schemas.risk import BuildOut, ReviewIn, RiskOut
from app.services.risk.service import RiskService
from app.services.tenancy.service import Principal

router = APIRouter(prefix="/risks", tags=["risks"])


def _service(request: Request, session: Session) -> RiskService:
    return RiskService(session, request.app.state.settings)


def _out(row: RiskItem) -> RiskOut:
    return RiskOut(
        id=row.id,
        category=row.category,
        nature=row.nature,
        code=row.code,
        subject=row.subject,
        title=row.title,
        severity=row.severity,
        likelihood=row.likelihood,
        score=row.score,
        band=row.band,
        rationale=row.rationale,
        evidence=row.evidence or [],
        status=row.status.value,
        reviewed_by=row.reviewed_by,
        reviewed_at=row.reviewed_at,
        review_note=row.review_note,
        first_seen_at=row.first_seen_at,
        last_seen_at=row.last_seen_at,
    )


@router.post("/register", response_model=BuildOut)
def build_register(
    request: Request,
    principal: Principal = Depends(require_permissions("risks:read")),
    session: Session = Depends(get_session),
) -> BuildOut:
    result = _service(request, session).build(principal)
    coverage = sum(1 for item in result.register.items if item.nature == "coverage")
    return BuildOut(
        items=len(result.register.items),
        risks=len(result.register.items) - coverage,
        coverage=coverage,
        created=result.created,
        updated=result.updated,
        bands=result.register.by_band(),
        documents=result.register.documents_seen,
        documents_without_facts=result.register.documents_without_facts,
        skipped=result.register.skipped,
    )


@router.get("", response_model=list[RiskOut])
def list_risks(
    request: Request,
    status: str | None = Query(default=None),
    band: str | None = Query(default=None),
    category: str | None = Query(default=None),
    nature: str | None = Query(default=None, description="risk or coverage"),
    principal: Principal = Depends(require_permissions("risks:read")),
    session: Session = Depends(get_session),
) -> list[RiskOut]:
    rows = _service(request, session).list(
        principal,
        status=RiskStatus(status) if status else None,
        band=band,
        category=category,
        nature=nature,
    )
    return [_out(row) for row in rows]


@router.get("/{risk_id}", response_model=RiskOut)
def get_risk(
    risk_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_permissions("risks:read")),
    session: Session = Depends(get_session),
) -> RiskOut:
    return _out(_service(request, session).get(principal, risk_id))


@router.post("/{risk_id}/review", response_model=RiskOut)
def review_risk(
    risk_id: uuid.UUID,
    payload: ReviewIn,
    request: Request,
    principal: Principal = Depends(require_permissions("risks:read")),
    session: Session = Depends(get_session),
) -> RiskOut:
    row = _service(request, session).review(
        principal, risk_id, action=payload.action, note=payload.note
    )
    return _out(row)
