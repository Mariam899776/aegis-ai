"""Roles, memberships and the permission grants they carry."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TenantScopedMixin, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.organization import Organization
    from app.db.models.user import User


class Role(Base, UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin):
    """A role belongs to one organization.

    The four seeded roles are ``is_system`` and cannot be deleted or renamed;
    their permission sets can be edited by an owner. Tenant-defined roles behave
    identically otherwise.
    """

    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_roles_organization_id_name"),
    )

    name: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str | None] = mapped_column(String(400), nullable=True)
    permissions: Mapped[list[str]] = mapped_column(ARRAY(String(60)), nullable=False, default=list)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    memberships: Mapped[list[Membership]] = relationship(back_populates="role")


class Membership(Base, UUIDPrimaryKeyMixin, TenantScopedMixin, TimestampMixin):
    """A user's place in a tenant, with exactly one role."""

    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "user_id", name="uq_memberships_organization_id_user_id"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("roles.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # Two foreign keys point at users (the member, and who invited them), so the
    # relationship has to say which one it follows.
    user: Mapped[User] = relationship(  # noqa: F821
        back_populates="memberships", foreign_keys=[user_id]
    )
    role: Mapped[Role] = relationship(back_populates="memberships")
    organization: Mapped[Organization] = relationship(  # noqa: F821
        back_populates="memberships"
    )
