"""Organization, membership and role management.

Rules enforced here rather than in routers:

* a caller can only act on rows in their own organization - the repository
  methods take the organization id from the principal, never from the request;
* the last owner of an organization cannot be demoted or removed, so a tenant can
  never lock itself out;
* system roles cannot be renamed or deleted, only re-permissioned;
* a role that still has members cannot be deleted;
* every mutation is audited in the same transaction.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.core.permissions import (
    ROLE_TEMPLATES,
    VALID_PERMISSIONS,
    granted_permissions,
    is_valid_permission,
)
from app.db.models import Membership, Organization, Role, RoleName, User
from app.db.repositories.users import RoleRepository, UserRepository
from app.services import audit
from app.services.auth.passwords import (
    PasswordPolicyError,
    hash_password,
    validate_password_strength,
)


@dataclass(frozen=True)
class Principal:
    """Who is making the request, resolved fresh from the database."""

    user: User
    membership: Membership
    organization: Organization
    permissions: frozenset[str]
    session_id: uuid.UUID | None = None
    request_id: str | None = None
    ip_address: str | None = None

    @property
    def user_id(self) -> uuid.UUID:
        return self.user.id

    @property
    def organization_id(self) -> uuid.UUID:
        return self.organization.id

    @property
    def role_id(self) -> uuid.UUID:
        return self.membership.role_id

    @property
    def role_name(self) -> str:
        return self.membership.role.name

    def can(self, permission: str) -> bool:
        return permission in self.permissions

    def require(self, permission: str) -> None:
        if not self.can(permission):
            raise ForbiddenError(f"This action requires the {permission} permission.")


class TenancyService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.users = UserRepository(session)
        self.roles = RoleRepository(session)

    # -- organization ------------------------------------------------------
    def update_organization(
        self, principal: Principal, *, name: str | None, settings_patch: dict | None
    ) -> Organization:
        principal.require("organization:write")
        organization = self.session.get(Organization, principal.organization_id)
        if organization is None:
            raise NotFoundError("Organization not found.")
        if name is not None:
            organization.name = name.strip()
        if settings_patch is not None:
            merged = dict(organization.settings or {})
            merged.update(settings_patch)
            organization.settings = merged
        audit.record(
            self.session,
            action="organization.update",
            organization_id=organization.id,
            actor_user_id=principal.user_id,
            resource_type="organization",
            resource_id=organization.id,
            request_id=principal.request_id,
            ip_address=principal.ip_address,
        )
        self.session.commit()
        return organization

    # -- members -----------------------------------------------------------
    def list_members(
        self, principal: Principal, *, limit: int, offset: int
    ) -> tuple[list[Membership], int]:
        principal.require("users:read")
        return self.users.members(principal.organization_id, limit=limit, offset=offset)

    def get_member(self, principal: Principal, membership_id: uuid.UUID) -> Membership:
        principal.require("users:read")
        membership = self.users.membership_by_id(principal.organization_id, membership_id)
        if membership is None:
            raise NotFoundError("Member not found.")
        return membership

    def add_member(
        self,
        principal: Principal,
        *,
        email: str,
        full_name: str,
        password: str,
        role_id: uuid.UUID,
    ) -> Membership:
        """Create a member with an initial password.

        There is no mailer yet, so an administrator sets the first password and
        hands it over directly; email invitations arrive with notifications. The
        created account is audited either way.
        """
        principal.require("users:write")
        role = self.roles.get(principal.organization_id, role_id)
        if role is None:
            raise NotFoundError("Role not found.")

        normalized = email.strip().lower()
        existing = self.users.by_email(normalized)
        if existing is not None:
            if self.users.membership(principal.organization_id, existing.id) is not None:
                raise ConflictError("That person is already a member of this organization.")
            raise ConflictError("An account with that email already exists.")

        try:
            validate_password_strength(
                password, email=normalized, min_length=self.settings.security.password_min_length
            )
        except PasswordPolicyError as exc:
            raise BadRequestError(str(exc)) from exc

        user = User(
            email=normalized,
            password_hash=hash_password(password),
            full_name=full_name.strip(),
            is_active=True,
        )
        self.session.add(user)
        self.session.flush()

        membership = Membership(
            organization_id=principal.organization_id,
            user_id=user.id,
            role_id=role.id,
            invited_by=principal.user_id,
        )
        self.session.add(membership)
        self.session.flush()

        audit.record(
            self.session,
            action="user.create",
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            resource_type="user",
            resource_id=user.id,
            request_id=principal.request_id,
            ip_address=principal.ip_address,
            details={"email": user.email, "role": role.name},
        )
        self.session.commit()
        return membership

    def update_member(
        self,
        principal: Principal,
        membership_id: uuid.UUID,
        *,
        role_id: uuid.UUID | None = None,
        is_active: bool | None = None,
        full_name: str | None = None,
    ) -> Membership:
        principal.require("users:write")
        membership = self.users.membership_by_id(principal.organization_id, membership_id)
        if membership is None:
            raise NotFoundError("Member not found.")

        if role_id is not None and role_id != membership.role_id:
            new_role = self.roles.get(principal.organization_id, role_id)
            if new_role is None:
                raise NotFoundError("Role not found.")
            if membership.role.name == RoleName.OWNER.value:
                self._guard_last_owner(principal.organization_id, membership)
            membership.role_id = new_role.id
            membership.role = new_role

        if is_active is not None and membership.user.is_active != is_active:
            if not is_active and membership.role.name == RoleName.OWNER.value:
                self._guard_last_owner(principal.organization_id, membership)
            if membership.user_id == principal.user_id and not is_active:
                raise ConflictError("You cannot deactivate your own account.")
            membership.user.is_active = is_active

        if full_name is not None:
            membership.user.full_name = full_name.strip()

        audit.record(
            self.session,
            action="user.update",
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            resource_type="user",
            resource_id=membership.user_id,
            request_id=principal.request_id,
            ip_address=principal.ip_address,
            details={"role": membership.role.name, "is_active": membership.user.is_active},
        )
        self.session.commit()
        return membership

    def remove_member(self, principal: Principal, membership_id: uuid.UUID) -> None:
        principal.require("users:write")
        membership = self.users.membership_by_id(principal.organization_id, membership_id)
        if membership is None:
            raise NotFoundError("Member not found.")
        if membership.user_id == principal.user_id:
            raise ConflictError("You cannot remove yourself from the organization.")
        if membership.role.name == RoleName.OWNER.value:
            self._guard_last_owner(principal.organization_id, membership)

        self.session.delete(membership)
        audit.record(
            self.session,
            action="user.remove",
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            resource_type="user",
            resource_id=membership.user_id,
            request_id=principal.request_id,
            ip_address=principal.ip_address,
        )
        self.session.commit()

    def _guard_last_owner(self, organization_id: uuid.UUID, membership: Membership) -> None:
        owners = self.users.count_members_with_role(organization_id, membership.role_id)
        if owners <= 1:
            raise ConflictError("An organization must keep at least one owner.")

    # -- roles -------------------------------------------------------------
    def list_roles(self, principal: Principal) -> list[Role]:
        principal.require("roles:read")
        return self.roles.list_for_org(principal.organization_id)

    def get_role(self, principal: Principal, role_id: uuid.UUID) -> Role:
        principal.require("roles:read")
        role = self.roles.get(principal.organization_id, role_id)
        if role is None:
            raise NotFoundError("Role not found.")
        return role

    def create_role(
        self, principal: Principal, *, name: str, description: str | None, permissions: list[str]
    ) -> Role:
        principal.require("roles:write")
        cleaned = self._validate_permissions(permissions)
        if self.roles.by_name(principal.organization_id, name.strip()) is not None:
            raise ConflictError("A role with that name already exists.")
        role = Role(
            organization_id=principal.organization_id,
            name=name.strip(),
            description=description,
            permissions=cleaned,
            is_system=False,
        )
        self.session.add(role)
        self.session.flush()
        audit.record(
            self.session,
            action="role.create",
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            resource_type="role",
            resource_id=role.id,
            request_id=principal.request_id,
            details={"name": role.name, "permissions": cleaned},
        )
        self.session.commit()
        return role

    def update_role(
        self,
        principal: Principal,
        role_id: uuid.UUID,
        *,
        name: str | None = None,
        description: str | None = None,
        permissions: list[str] | None = None,
    ) -> Role:
        principal.require("roles:write")
        role = self.roles.get(principal.organization_id, role_id)
        if role is None:
            raise NotFoundError("Role not found.")

        if name is not None and name.strip() != role.name:
            if role.is_system:
                raise ConflictError("System roles cannot be renamed.")
            if self.roles.by_name(principal.organization_id, name.strip()) is not None:
                raise ConflictError("A role with that name already exists.")
            role.name = name.strip()

        if description is not None:
            role.description = description

        if permissions is not None:
            cleaned = self._validate_permissions(permissions)
            if role.name == RoleName.OWNER.value and "*" not in cleaned:
                raise ConflictError("The owner role must keep full permissions.")
            role.permissions = cleaned

        audit.record(
            self.session,
            action="role.update",
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            resource_type="role",
            resource_id=role.id,
            request_id=principal.request_id,
            details={"name": role.name, "permissions": list(role.permissions)},
        )
        self.session.commit()
        return role

    def delete_role(self, principal: Principal, role_id: uuid.UUID) -> None:
        principal.require("roles:write")
        role = self.roles.get(principal.organization_id, role_id)
        if role is None:
            raise NotFoundError("Role not found.")
        if role.is_system:
            raise ConflictError("System roles cannot be deleted.")
        if self.users.count_members_with_role(principal.organization_id, role.id) > 0:
            raise ConflictError("Reassign the members of this role before deleting it.")

        self.session.delete(role)
        audit.record(
            self.session,
            action="role.delete",
            organization_id=principal.organization_id,
            actor_user_id=principal.user_id,
            resource_type="role",
            resource_id=role.id,
            request_id=principal.request_id,
            details={"name": role.name},
        )
        self.session.commit()

    def _validate_permissions(self, permissions: list[str]) -> list[str]:
        unknown = [value for value in permissions if not is_valid_permission(value)]
        if unknown:
            raise ConflictError(f"Unknown permission: {', '.join(sorted(unknown))}.")
        # Drop duplicates while keeping the order the caller sent.
        return list(dict.fromkeys(permissions))

    # -- principal ---------------------------------------------------------
    def build_principal(self, user: User, membership: Membership) -> Principal:
        organization = membership.organization
        return Principal(
            user=user,
            membership=membership,
            organization=organization,
            permissions=granted_permissions(list(membership.role.permissions)),
        )

    def principal_for(self, organization_id: uuid.UUID, user_id: uuid.UUID) -> Principal:
        """Rebuild a principal from stored ids, for work that outlives a request.

        A background job, a resumed run or a worker holds ids, not a token. Permissions
        are resolved now rather than carried from when the work started, so a revoked
        role takes effect on the next step instead of at the next login.
        """
        user = self.users.by_id(user_id)
        if user is None or not user.is_active:
            raise ForbiddenError("The user for this run is no longer active.")
        membership = self.users.membership(organization_id, user_id)
        if membership is None:
            raise ForbiddenError(
                "The user for this run is no longer a member of this organization."
            )
        return self.build_principal(user, membership)

    def seeded_role_permissions(self, role_name: RoleName) -> list[str]:
        return list(ROLE_TEMPLATES[role_name][1])

    def all_permissions(self) -> list[str]:
        return sorted(VALID_PERMISSIONS)
