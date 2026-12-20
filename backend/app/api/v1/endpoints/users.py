"""Organization members.

Every route works on a membership id inside the caller's organization. A
membership id from another tenant returns 404, never 403, so ids cannot be probed.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import get_tenancy_service, require_permissions
from app.schemas.common import Page, PageMeta
from app.schemas.tenancy import MemberCreate, MemberOut, MemberUpdate
from app.services.tenancy.service import Principal, TenancyService

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=Page[MemberOut], summary="List members of the organization")
def list_members(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_permissions("users:read")),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> Page[MemberOut]:
    rows, total = tenancy.list_members(principal, limit=limit, offset=offset)
    return Page[MemberOut](
        items=[MemberOut.from_membership(row) for row in rows],
        meta=PageMeta(total=total, limit=limit, offset=offset, has_more=offset + len(rows) < total),
    )


@router.post(
    "",
    response_model=MemberOut,
    status_code=status.HTTP_201_CREATED,
    summary="Add a member with an initial password",
)
def create_member(
    payload: MemberCreate,
    principal: Principal = Depends(require_permissions("users:write")),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> MemberOut:
    membership = tenancy.add_member(
        principal,
        email=payload.email,
        full_name=payload.full_name,
        password=payload.password,
        role_id=payload.role_id,
    )
    return MemberOut.from_membership(membership)


@router.get("/{membership_id}", response_model=MemberOut, summary="One member")
def get_member(
    membership_id: uuid.UUID,
    principal: Principal = Depends(require_permissions("users:read")),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> MemberOut:
    return MemberOut.from_membership(tenancy.get_member(principal, membership_id))


@router.patch(
    "/{membership_id}", response_model=MemberOut, summary="Change role, name or active state"
)
def update_member(
    membership_id: uuid.UUID,
    payload: MemberUpdate,
    principal: Principal = Depends(require_permissions("users:write")),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> MemberOut:
    membership = tenancy.update_member(
        principal,
        membership_id,
        role_id=payload.role_id,
        is_active=payload.is_active,
        full_name=payload.full_name,
    )
    return MemberOut.from_membership(membership)


@router.delete(
    "/{membership_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Remove a member"
)
def remove_member(
    membership_id: uuid.UUID,
    principal: Principal = Depends(require_permissions("users:write")),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> Response:
    tenancy.remove_member(principal, membership_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
