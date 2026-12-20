"""Document access, including document-level permissions.

The rule that makes this a security boundary rather than a filter:

* every query starts from the caller's organization, so another tenant's document
  id is indistinguishable from a non-existent one;
* a document with no permission rows inherits the tenant default;
* once rows exist, only the listed users and roles can see it, and an
  administrator holding ``documents:manage`` still needs the row to be in their
  own tenant.

The permission filter is built as SQL, not applied to results afterwards, so a
restricted document can never occupy a row in a list a caller is allowed to see.
"""

from __future__ import annotations

import uuid

from sqlalchemy import ColumnElement, and_, exists, or_, select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Document, DocumentPermission, SubjectType
from app.db.models.enums import DocumentPermissionLevel

LEVEL_ORDER: dict[DocumentPermissionLevel, int] = {
    DocumentPermissionLevel.READ: 1,
    DocumentPermissionLevel.WRITE: 2,
    DocumentPermissionLevel.MANAGE: 3,
}


def _grant_for(
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    role_id: uuid.UUID,
    required: DocumentPermissionLevel,
) -> ColumnElement[bool]:
    """SQL condition: a permission row for this user or role that meets ``required``."""
    levels = [level for level, rank in LEVEL_ORDER.items() if rank >= LEVEL_ORDER[required]]
    return exists().where(
        and_(
            DocumentPermission.document_id == Document.id,
            DocumentPermission.organization_id == organization_id,
            DocumentPermission.permission.in_(levels),
            or_(
                and_(
                    DocumentPermission.subject_type == SubjectType.USER,
                    DocumentPermission.subject_id == user_id,
                ),
                and_(
                    DocumentPermission.subject_type == SubjectType.ROLE,
                    DocumentPermission.subject_id == role_id,
                ),
            ),
        )
    )


def _has_any_grant() -> ColumnElement[bool]:
    return exists().where(
        and_(
            DocumentPermission.document_id == Document.id,
            DocumentPermission.organization_id == Document.organization_id,
        )
    )


class DocumentRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_for_tenant(self, organization_id: uuid.UUID, document_id: uuid.UUID) -> Document | None:
        stmt = select(Document).where(
            Document.organization_id == organization_id,
            Document.id == document_id,
            Document.deleted_at.is_(None),
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def visible_to(
        self,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        role_id: uuid.UUID,
        required: DocumentPermissionLevel = DocumentPermissionLevel.READ,
    ) -> list[Document]:
        """Documents this principal may access, filtered in SQL."""
        stmt = (
            select(Document)
            .where(
                Document.organization_id == organization_id,
                Document.deleted_at.is_(None),
                or_(
                    ~_has_any_grant(),
                    _grant_for(organization_id, user_id, role_id, required),
                ),
            )
            .order_by(Document.created_at.desc())
        )
        return list(self.session.execute(stmt).scalars())

    def readable_ids(
        self,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        role_id: uuid.UUID,
        *,
        required: DocumentPermissionLevel = DocumentPermissionLevel.READ,
        unrestricted: bool = False,
        document_ids: list[uuid.UUID] | None = None,
    ) -> list[uuid.UUID]:
        """The ids of documents this principal may read, resolved in SQL.

        Retrieval needs ids rather than rows: the vector query takes a document
        filter, and building that filter from an SQL-resolved set keeps the
        permission decision in the database rather than in a post-filter.
        """
        stmt = select(Document.id).where(
            Document.organization_id == organization_id,
            Document.deleted_at.is_(None),
        )
        if not unrestricted:
            stmt = stmt.where(
                or_(
                    ~_has_any_grant(),
                    _grant_for(organization_id, user_id, role_id, required),
                )
            )
        if document_ids:
            stmt = stmt.where(Document.id.in_(document_ids))
        return list(self.session.execute(stmt).scalars())

    def permissions(
        self, organization_id: uuid.UUID, document_id: uuid.UUID
    ) -> list[DocumentPermission]:
        stmt = (
            select(DocumentPermission)
            .where(
                DocumentPermission.organization_id == organization_id,
                DocumentPermission.document_id == document_id,
            )
            .options(selectinload(DocumentPermission.document))
            .order_by(DocumentPermission.created_at)
        )
        return list(self.session.execute(stmt).scalars())

    def replace_permissions(
        self,
        organization_id: uuid.UUID,
        document: Document,
        entries: list[tuple[SubjectType, uuid.UUID, DocumentPermissionLevel]],
        *,
        granted_by: uuid.UUID | None,
    ) -> list[DocumentPermission]:
        for existing in self.permissions(organization_id, document.id):
            self.session.delete(existing)
        self.session.flush()
        created = []
        for subject_type, subject_id, level in entries:
            row = DocumentPermission(
                organization_id=organization_id,
                document_id=document.id,
                subject_type=subject_type,
                subject_id=subject_id,
                permission=level,
                granted_by=granted_by,
            )
            self.session.add(row)
            created.append(row)
        self.session.flush()
        return created
