"""Organization, member and role models."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    settings: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class OrganizationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    settings: dict[str, Any] | None = None


class RoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None = None
    permissions: list[str]
    is_system: bool


class RoleCreate(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    description: str | None = Field(default=None, max_length=400)
    permissions: list[str] = Field(default_factory=list)


class RoleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=60)
    description: str | None = Field(default=None, max_length=400)
    permissions: list[str] | None = None


class MemberOut(BaseModel):
    id: uuid.UUID = Field(description="Membership id, not the user id.")
    user_id: uuid.UUID
    email: str
    full_name: str
    role: RoleOut
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None

    @classmethod
    def from_membership(cls, membership: Any) -> MemberOut:
        return cls(
            id=membership.id,
            user_id=membership.user_id,
            email=membership.user.email,
            full_name=membership.user.full_name,
            role=RoleOut.model_validate(membership.role),
            is_active=membership.user.is_active,
            created_at=membership.created_at,
            last_login_at=membership.user.last_login_at,
        )


class MemberCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=12, max_length=256)
    role_id: uuid.UUID


class MemberUpdate(BaseModel):
    role_id: uuid.UUID | None = None
    is_active: bool | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=200)


class PermissionCatalogue(BaseModel):
    permissions: list[str]
