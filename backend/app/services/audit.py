"""Audit recording.

Called from services, not from routers, so an action cannot be performed without
its audit row. A failure to write the audit row rolls back the action: an
unlogged privileged change is treated as a failed change.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import ActorType, AuditLog, AuditOutcome


def record(
    session: Session,
    *,
    action: str,
    organization_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    actor_type: ActorType = ActorType.USER,
    resource_type: str | None = None,
    resource_id: str | uuid.UUID | None = None,
    outcome: AuditOutcome = AuditOutcome.SUCCESS,
    ip_address: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    entry = AuditLog(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        actor_type=actor_type,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        outcome=outcome,
        ip_address=ip_address,
        user_agent=(user_agent or None) and user_agent[:400],
        request_id=request_id,
        details=details or {},
    )
    session.add(entry)
    return entry
