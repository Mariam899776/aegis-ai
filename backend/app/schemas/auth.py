"""Authentication request and response models."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterRequest(BaseModel):
    organization_name: str = Field(
        min_length=2, max_length=200, examples=["Northwind Industrial Group"]
    )
    full_name: str = Field(min_length=2, max_length=200, examples=["Mariam Shebl"])
    email: EmailStr
    password: str = Field(min_length=12, max_length=256, examples=["a-long-unique-passphrase-1"])


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=512)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=512)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class SwitchOrganizationRequest(BaseModel):
    organization_id: uuid.UUID


class OrganizationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str


class MembershipSummary(BaseModel):
    organization: OrganizationSummary
    role: str
    permissions: list[str]


class UserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    last_login_at: datetime | None = None


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105 - a scheme name, not a credential
    expires_in: int = Field(description="Access token lifetime in seconds.")
    user: UserSummary
    organization: OrganizationSummary
    role: str
    permissions: list[str]


class MeResponse(BaseModel):
    user: UserSummary
    organization: OrganizationSummary
    role: str
    permissions: list[str]
    memberships: list[MembershipSummary]
