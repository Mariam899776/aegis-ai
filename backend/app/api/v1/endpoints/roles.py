"""Roles and their permissions, scoped to one organization."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import get_tenancy_service, require_permissions
from app.schemas.tenancy import PermissionCatalogue, RoleCreate, RoleOut, RoleUpdate
from app.services.tenancy.service import Principal, TenancyService

router = APIRouter(prefix="/roles", tags=["roles"])


@router.get("", response_model=list[RoleOut], summary="List roles")
def list_roles(
    principal: Principal = Depends(require_permissions("roles:read")),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> list[RoleOut]:
    return [RoleOut.model_validate(role) for role in tenancy.list_roles(principal)]


@router.get(
    "/permissions",
    response_model=PermissionCatalogue,
    summary="Every permission the platform defines",
)
def list_permissions(
    principal: Principal = Depends(require_permissions("roles:read")),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> PermissionCatalogue:
    return PermissionCatalogue(permissions=tenancy.all_permissions())


@router.post(
    "", response_model=RoleOut, status_code=status.HTTP_201_CREATED, summary="Create a role"
)
def create_role(
    payload: RoleCreate,
    principal: Principal = Depends(require_permissions("roles:write")),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> RoleOut:
    role = tenancy.create_role(
        principal,
        name=payload.name,
        description=payload.description,
        permissions=payload.permissions,
    )
    return RoleOut.model_validate(role)


@router.get("/{role_id}", response_model=RoleOut, summary="One role")
def get_role(
    role_id: uuid.UUID,
    principal: Principal = Depends(require_permissions("roles:read")),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> RoleOut:
    return RoleOut.model_validate(tenancy.get_role(principal, role_id))


@router.patch("/{role_id}", response_model=RoleOut, summary="Change a role")
def update_role(
    role_id: uuid.UUID,
    payload: RoleUpdate,
    principal: Principal = Depends(require_permissions("roles:write")),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> RoleOut:
    role = tenancy.update_role(
        principal,
        role_id,
        name=payload.name,
        description=payload.description,
        permissions=payload.permissions,
    )
    return RoleOut.model_validate(role)


@router.delete("/{role_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a role")
def delete_role(
    role_id: uuid.UUID,
    principal: Principal = Depends(require_permissions("roles:write")),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> Response:
    tenancy.delete_role(principal, role_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
