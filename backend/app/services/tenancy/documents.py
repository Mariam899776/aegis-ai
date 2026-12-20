"""Document access decisions.

Two questions are answered here, and both are enforced in SQL by
:class:`app.db.repositories.documents.DocumentRepository` so a caller cannot get
a restricted row back at all:

* may this principal see this document (read)?
* may this principal change its permissions (manage)?

Rules:

1. A document in another organization is treated as non-existent (404, not 403).
2. ``documents:manage`` in the tenant permits reading any document in that tenant.
3. A document with no permission rows inherits the tenant default: any member
   holding the required permission on documents.
4. A document with permission rows is restricted to the listed users and roles.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.models import Document, DocumentPermission, SubjectType
from app.db.models.enums import DocumentPermissionLevel
from app.db.repositories.documents import LEVEL_ORDER, DocumentRepository
from app.services import audit
from app.services.tenancy.service import Principal


class DocumentAccessService:
    def __init__(self, session: Session) -> None:
        self.session = session
        self.documents = DocumentRepository(session)

    def get_readable(self, principal: Principal, document_id: uuid.UUID) -> Document:
        document = self.documents.get_for_tenant(principal.organization_id, document_id)
        if document is None:
            raise NotFoundError("Document not found.")
        if not self.can(principal, document, DocumentPermissionLevel.READ):
            # Deliberately the same error as "does not exist": whether a
            # restricted document exists is itself information.
            raise NotFoundError("Document not found.")
        return document

    def can(
        self, principal: Principal, document: Document, required: DocumentPermissionLevel
    ) -> bool:
        if document.organization_id != principal.organization_id:
            return False
        if principal.can("documents:manage"):
            return True
        if not principal.can("documents:read"):
            return False
        if required is DocumentPermissionLevel.READ:
            pass
        elif required is DocumentPermissionLevel.WRITE and not principal.can("documents:write"):
            return False

        grants = self.documents.permissions(principal.organization_id, document.id)
        if not grants:
            return True
        for grant in grants:
            matches = (
                grant.subject_type is SubjectType.USER and grant.subject_id == principal.user_id
            ) or (grant.subject_type is SubjectType.ROLE and grant.subject_id == principal.role_id)
            if matches and LEVEL_ORDER[grant.permission] >= LEVEL_ORDER[required]:
                return True
        return False

    def list_permissions(
        self, principal: Principal, document_id: uuid.UUID
    ) -> list[DocumentPermission]:
        document = self.get_readable(principal, document_id)
        return self.documents.permissions(principal.organization_id, document.id)

    def replace_permissions(
        self,
        principal: Principal,
        document_id: uuid.UUID,
        entries: list[tuple[SubjectType, uuid.UUID, DocumentPermissionLevel]],
    ) -> list[DocumentPermission]:
        principal.require("documents:manage")
        document = self.documents.get_for_tenant(principal.organization_id, document_id)
        if document is None:
            raise NotFoundError("Document not found.")

        created = self.documents.replace_permissions(
            principal.organization_id, document, entries, granted_by=principal.user_id
        )
        audit.record(
            self.session,
            action="document.permissions_replace",
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            resource_type="document",
            resource_id=document.id,
            request_id=principal.request_id,
            details={
                "grants": [
                    {
                        "subject_type": entry[0].value,
                        "subject_id": str(entry[1]),
                        "permission": entry[2].value,
                    }
                    for entry in entries
                ]
            },
        )
        self.session.commit()
        return created
