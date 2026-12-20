"""Document permission models.

Document listing, upload and metadata arrive in Milestone 3; what exists now is
the access-control surface those endpoints will be built on.
"""

from __future__ import annotations

import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.db.models.enums import DocumentPermissionLevel, SubjectType


class DocumentPermissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject_type: SubjectType
    subject_id: uuid.UUID
    permission: DocumentPermissionLevel


class DocumentPermissionGrant(BaseModel):
    subject_type: SubjectType
    subject_id: uuid.UUID
    permission: DocumentPermissionLevel = DocumentPermissionLevel.READ


class DocumentPermissionsUpdate(BaseModel):
    grants: list[DocumentPermissionGrant] = Field(
        default_factory=list,
        description=(
            "Replaces the document's access list. An empty list restores the tenant default."
        ),
    )


class DocumentPermissionsOut(BaseModel):
    document_id: uuid.UUID
    restricted: bool = Field(description="True when the document has an explicit access list.")
    grants: list[DocumentPermissionOut]
