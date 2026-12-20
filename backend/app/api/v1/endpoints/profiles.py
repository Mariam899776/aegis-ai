"""Supplier profiles: what the documents say about a supplier, with sources.

Read-only. Nothing here writes: a profile is derived on request from the organization's
documents and the register's findings, and every line carries the document it came from.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_permissions
from app.services.profiles.service import ProfileService
from app.services.risk.service import RiskService
from app.services.tenancy.service import Principal

router = APIRouter(prefix="/profiles", tags=["profiles"])


def _service(request: Request, session: Session) -> ProfileService:
    return ProfileService(RiskService(session, request.app.state.settings))


@router.get("/suppliers")
def list_suppliers(
    request: Request,
    principal: Principal = Depends(require_permissions("risks:read")),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    rows, summary = _service(request, session).list(principal)
    return {"suppliers": rows, "corpus": summary}


@router.get("/suppliers/{name}")
def get_supplier(
    name: str,
    request: Request,
    principal: Principal = Depends(require_permissions("risks:read")),
    session: Session = Depends(get_session),
) -> dict[str, Any]:
    profile = _service(request, session).get(principal, name)
    if profile is None:
        raise HTTPException(
            status_code=404,
            detail="No document in this organization names a supplier by that name.",
        )
    return profile
