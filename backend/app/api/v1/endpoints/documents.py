"""Document access control.

Document upload, listing and metadata are Milestone 3. These two endpoints exist
now because document-level permissions are an authorization boundary, and the
rest of Milestone 3 will build on them rather than around them.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_permissions
from app.schemas.documents import (
    DocumentPermissionOut,
    DocumentPermissionsOut,
    DocumentPermissionsUpdate,
)
from app.services.tenancy.documents import DocumentAccessService
from app.services.tenancy.service import Principal

router = APIRouter(prefix="/documents", tags=["documents"])


def get_document_access(session: Session = Depends(get_session)) -> DocumentAccessService:
    return DocumentAccessService(session)


@router.get(
    "/{document_id}/permissions",
    response_model=DocumentPermissionsOut,
    summary="Who can access this document",
)
def get_document_permissions(
    document_id: uuid.UUID,
    principal: Principal = Depends(require_permissions("documents:read")),
    access: DocumentAccessService = Depends(get_document_access),
) -> DocumentPermissionsOut:
    grants = access.list_permissions(principal, document_id)
    return DocumentPermissionsOut(
        document_id=document_id,
        restricted=bool(grants),
        grants=[DocumentPermissionOut.model_validate(grant) for grant in grants],
    )


@router.put(
    "/{document_id}/permissions",
    response_model=DocumentPermissionsOut,
    summary="Replace the access list (empty list restores the tenant default)",
)
def replace_document_permissions(
    document_id: uuid.UUID,
    payload: DocumentPermissionsUpdate,
    principal: Principal = Depends(require_permissions("documents:manage")),
    access: DocumentAccessService = Depends(get_document_access),
) -> DocumentPermissionsOut:
    entries = [(grant.subject_type, grant.subject_id, grant.permission) for grant in payload.grants]
    grants = access.replace_permissions(principal, document_id, entries)
    return DocumentPermissionsOut(
        document_id=document_id,
        restricted=bool(grants),
        grants=[DocumentPermissionOut.model_validate(grant) for grant in grants],
    )
