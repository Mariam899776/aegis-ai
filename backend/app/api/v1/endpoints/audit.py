"""Audit log reads.

Read-only by construction: there is no create, update or delete endpoint, and the
application role is granted INSERT and SELECT only in production. Every query is
scoped to the caller's organization.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_permissions
from app.db.models import AuditLog
from app.schemas.audit import AuditLogOut
from app.schemas.common import Page, PageMeta
from app.services.tenancy.service import Principal

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get(
    "/logs", response_model=Page[AuditLogOut], summary="Audit entries for this organization"
)
def list_audit_logs(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    action: str | None = Query(default=None, max_length=80),
    outcome: str | None = Query(default=None, max_length=20),
    actor_user_id: uuid.UUID | None = None,
    since: datetime | None = None,
    principal: Principal = Depends(require_permissions("audit:read")),
    session: Session = Depends(get_session),
) -> Page[AuditLogOut]:
    base: Select = select(AuditLog).where(AuditLog.organization_id == principal.organization_id)
    if action:
        base = base.where(AuditLog.action == action)
    if outcome:
        base = base.where(AuditLog.outcome == outcome)
    if actor_user_id:
        base = base.where(AuditLog.actor_user_id == actor_user_id)
    if since:
        base = base.where(AuditLog.created_at >= since)

    total = int(session.execute(select(func.count()).select_from(base.subquery())).scalar_one())
    rows = list(
        session.execute(
            base.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)
        ).scalars()
    )
    return Page[AuditLogOut](
        items=[AuditLogOut.model_validate(row) for row in rows],
        meta=PageMeta(total=total, limit=limit, offset=offset, has_more=offset + len(rows) < total),
    )
