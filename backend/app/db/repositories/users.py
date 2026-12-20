"""User and membership access.

``users`` is global, so it has no tenant column. Everything that decides *what a
user may see* goes through memberships, which are tenant-scoped.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.db.models import Membership, RefreshToken, Role, User


class UserRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def by_email(self, email: str) -> User | None:
        stmt = select(User).where(func.lower(User.email) == email.strip().lower())
        return self.session.execute(stmt).scalar_one_or_none()

    def by_id(self, user_id: uuid.UUID) -> User | None:
        return self.session.get(User, user_id)

    def add(self, user: User) -> User:
        self.session.add(user)
        return user

    # -- memberships -------------------------------------------------------
    def membership(self, organization_id: uuid.UUID, user_id: uuid.UUID) -> Membership | None:
        stmt = (
            select(Membership)
            .options(joinedload(Membership.role), joinedload(Membership.user))
            .where(Membership.organization_id == organization_id, Membership.user_id == user_id)
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def membership_by_id(
        self, organization_id: uuid.UUID, membership_id: uuid.UUID
    ) -> Membership | None:
        stmt = (
            select(Membership)
            .options(joinedload(Membership.role), joinedload(Membership.user))
            .where(Membership.organization_id == organization_id, Membership.id == membership_id)
        )
        return self.session.execute(stmt).scalar_one_or_none()

    def memberships_for_user(self, user_id: uuid.UUID) -> list[Membership]:
        stmt = (
            select(Membership)
            .options(joinedload(Membership.role), joinedload(Membership.organization))
            .where(Membership.user_id == user_id)
            .order_by(Membership.created_at)
        )
        return list(self.session.execute(stmt).scalars())

    def members(
        self, organization_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[Membership], int]:
        stmt = (
            select(Membership)
            .options(joinedload(Membership.role), joinedload(Membership.user))
            .where(Membership.organization_id == organization_id)
            .order_by(Membership.created_at)
        )
        rows = list(self.session.execute(stmt.limit(limit).offset(offset)).scalars())
        total = int(
            self.session.execute(
                select(func.count())
                .select_from(Membership)
                .where(Membership.organization_id == organization_id)
            ).scalar_one()
        )
        return rows, total

    def count_members_with_role(self, organization_id: uuid.UUID, role_id: uuid.UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(Membership)
            .where(Membership.organization_id == organization_id, Membership.role_id == role_id)
        )
        return int(self.session.execute(stmt).scalar_one())

    # -- refresh tokens ----------------------------------------------------
    def refresh_token_by_hash(self, token_hash: str) -> RefreshToken | None:
        stmt = select(RefreshToken).where(RefreshToken.token_hash == token_hash)
        return self.session.execute(stmt).scalar_one_or_none()

    def revoke_family(self, user_id: uuid.UUID, family_id: uuid.UUID, *, now: object) -> int:
        stmt = select(RefreshToken).where(
            RefreshToken.user_id == user_id,
            RefreshToken.family_id == family_id,
            RefreshToken.revoked_at.is_(None),
        )
        rows = list(self.session.execute(stmt).scalars())
        for row in rows:
            row.revoked_at = now  # type: ignore[assignment]
        return len(rows)

    def revoke_all_for_user(
        self, user_id: uuid.UUID, *, now: object, except_family: uuid.UUID | None = None
    ) -> int:
        stmt = select(RefreshToken).where(
            RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)
        )
        if except_family is not None:
            stmt = stmt.where(RefreshToken.family_id != except_family)
        rows = list(self.session.execute(stmt).scalars())
        for row in rows:
            row.revoked_at = now  # type: ignore[assignment]
        return len(rows)


class RoleRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_for_org(self, organization_id: uuid.UUID) -> list[Role]:
        stmt = select(Role).where(Role.organization_id == organization_id).order_by(Role.created_at)
        return list(self.session.execute(stmt).scalars())

    def get(self, organization_id: uuid.UUID, role_id: uuid.UUID) -> Role | None:
        stmt = select(Role).where(Role.organization_id == organization_id, Role.id == role_id)
        return self.session.execute(stmt).scalar_one_or_none()

    def by_name(self, organization_id: uuid.UUID, name: str) -> Role | None:
        stmt = select(Role).where(Role.organization_id == organization_id, Role.name == name)
        return self.session.execute(stmt).scalar_one_or_none()

    def add(self, role: Role) -> Role:
        self.session.add(role)
        return role
