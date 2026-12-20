"""The caller's organization.

There is no ``/organizations/{id}``: a caller reads and edits the organization
their token is scoped to, so there is no id to tamper with.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_tenancy_service, require_permissions
from app.schemas.tenancy import OrganizationOut, OrganizationUpdate
from app.services.tenancy.service import Principal, TenancyService

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.get("/current", response_model=OrganizationOut, summary="Current organization")
def current_organization(
    principal: Principal = Depends(require_permissions("organization:read")),
) -> OrganizationOut:
    return OrganizationOut.model_validate(principal.organization)


@router.patch("/current", response_model=OrganizationOut, summary="Update the current organization")
def update_organization(
    payload: OrganizationUpdate,
    principal: Principal = Depends(require_permissions("organization:write")),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> OrganizationOut:
    organization = tenancy.update_organization(
        principal, name=payload.name, settings_patch=payload.settings
    )
    return OrganizationOut.model_validate(organization)
