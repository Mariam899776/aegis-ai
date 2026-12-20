"""Repository base classes.

Every tenant-owned table is reached through :class:`TenantRepository`, whose
read and write helpers all take ``organization_id`` from the caller's principal.
There is no method that fetches a row by id alone, which is what makes a missing
tenant filter a design error rather than a forgotten `WHERE`.
"""

from __future__ import annotations

import uuid
from typing import Generic, TypeVar

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.db.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class Repository(Generic[ModelT]):
    model: type[ModelT]

    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, instance: ModelT) -> ModelT:
        self.session.add(instance)
        return instance

    def delete(self, instance: ModelT) -> None:
        self.session.delete(instance)


class TenantRepository(Repository[ModelT]):
    """Reads and writes that are always scoped to one organization."""

    def base_query(self, organization_id: uuid.UUID) -> Select[tuple[ModelT]]:
        return select(self.model).where(self.model.organization_id == organization_id)  # type: ignore[attr-defined]

    def get(self, organization_id: uuid.UUID, entity_id: uuid.UUID) -> ModelT | None:
        """Fetch by id inside the tenant. Returns None for another tenant's row.

        Callers translate None into a 404 rather than a 403: telling a caller that
        an id exists in another tenant is itself a disclosure.
        """
        stmt = self.base_query(organization_id).where(self.model.id == entity_id)  # type: ignore[attr-defined]
        return self.session.execute(stmt).scalar_one_or_none()

    def count(self, organization_id: uuid.UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(self.model)
            .where(self.model.organization_id == organization_id)  # type: ignore[attr-defined]
        )
        return int(self.session.execute(stmt).scalar_one())

    def list_page(
        self, organization_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[ModelT], int]:
        stmt = self.base_query(organization_id).order_by(self.model.created_at.desc())  # type: ignore[attr-defined]
        rows = list(self.session.execute(stmt.limit(limit).offset(offset)).scalars())
        return rows, self.count(organization_id)
