"""Authentication: registration, login, refresh rotation, logout, password change.

Design notes that matter:

* **Uniform failure.** A wrong password and an unknown email return the same error
  and take the same code path, so the endpoint cannot be used to enumerate users.
* **Lockout before hashing.** A locked account is rejected before Argon2 runs,
  which also denies an attacker the CPU cost signal.
* **Rotation with reuse detection.** A refresh token is single-use. Presenting one
  that was already rotated means the chain leaked, so the whole family is revoked
  and the user has to sign in again.
* **Audit inside the transaction.** Every attempt that matters is recorded by the
  same transaction that performs it.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import BadRequestError, ConflictError, ForbiddenError, UnauthorizedError
from app.core.logging import get_logger
from app.db.models import (
    ActorType,
    AuditOutcome,
    Membership,
    Organization,
    RefreshToken,
    Role,
    RoleName,
    User,
    slugify,
)
from app.db.repositories.users import RoleRepository, UserRepository
from app.services import audit
from app.services.auth.passwords import (
    PasswordPolicyError,
    hash_password,
    needs_rehash,
    validate_password_strength,
    verify_password,
)
from app.services.auth.tokens import (
    TokenError,
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_refresh_token,
    refresh_expiry,
)

logger = get_logger(__name__)

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15

# A real Argon2id hash of a throwaway password, verified against when the account
# does not exist so that the unknown-account path costs the same as a wrong
# password. Computed once at import.
_DUMMY_HASH = hash_password("timing-equalisation-placeholder")


@dataclass(frozen=True)
class TokenPair:
    access_token: str
    refresh_token: str
    expires_in: int
    session_id: uuid.UUID


@dataclass(frozen=True)
class RequestContext:
    ip_address: str | None = None
    user_agent: str | None = None
    request_id: str | None = None


class AuthService:
    def __init__(self, session: Session, settings: Settings) -> None:
        self.session = session
        self.settings = settings
        self.users = UserRepository(session)
        self.roles = RoleRepository(session)

    # -- registration ------------------------------------------------------
    def register(
        self,
        *,
        organization_name: str,
        email: str,
        password: str,
        full_name: str,
        context: RequestContext,
    ) -> tuple[User, Organization, TokenPair]:
        normalized = email.strip().lower()
        if self.users.by_email(normalized) is not None:
            raise ConflictError("An account with that email already exists.")

        try:
            validate_password_strength(
                password, email=normalized, min_length=self.settings.security.password_min_length
            )
        except PasswordPolicyError as exc:
            raise BadRequestError(str(exc)) from exc

        organization = Organization(name=organization_name.strip(), slug=slugify(organization_name))
        self.session.add(organization)
        self.session.flush()

        roles = self._seed_roles(organization.id)
        owner_role = roles[RoleName.OWNER]

        user = User(
            email=normalized,
            password_hash=hash_password(password),
            full_name=full_name.strip(),
            is_active=True,
            last_login_at=datetime.now(timezone.utc),
        )
        self.session.add(user)
        self.session.flush()

        membership = Membership(
            organization_id=organization.id, user_id=user.id, role_id=owner_role.id
        )
        self.session.add(membership)
        self.session.flush()

        tokens = self._issue_tokens(user, organization.id, context)
        audit.record(
            self.session,
            action="auth.register",
            organization_id=organization.id,
            actor_user_id=user.id,
            resource_type="organization",
            resource_id=organization.id,
            ip_address=context.ip_address,
            user_agent=context.user_agent,
            request_id=context.request_id,
            details={"email": user.email},
        )
        self.session.commit()
        return user, organization, tokens

    # -- login -------------------------------------------------------------
    def login(
        self, *, email: str, password: str, context: RequestContext
    ) -> tuple[User, Organization, TokenPair]:
        normalized = email.strip().lower()
        user = self.users.by_email(normalized)

        if user is None:
            # Hash anyway so a missing account and a wrong password take
            # comparable time.
            verify_password(_DUMMY_HASH, password)
            audit.record(
                self.session,
                action="auth.login",
                outcome=AuditOutcome.DENIED,
                ip_address=context.ip_address,
                user_agent=context.user_agent,
                request_id=context.request_id,
                details={"email": normalized, "reason": "unknown_account"},
            )
            self.session.commit()
            raise UnauthorizedError("Email or password is incorrect.")

        now = datetime.now(timezone.utc)
        if user.locked_until is not None and user.locked_until > now:
            audit.record(
                self.session,
                action="auth.login",
                outcome=AuditOutcome.DENIED,
                actor_user_id=user.id,
                ip_address=context.ip_address,
                user_agent=context.user_agent,
                request_id=context.request_id,
                details={"reason": "account_locked"},
            )
            self.session.commit()
            raise UnauthorizedError("Account is temporarily locked. Try again later.")

        if not user.is_active:
            audit.record(
                self.session,
                action="auth.login",
                outcome=AuditOutcome.DENIED,
                actor_user_id=user.id,
                ip_address=context.ip_address,
                user_agent=context.user_agent,
                request_id=context.request_id,
                details={"reason": "inactive"},
            )
            self.session.commit()
            raise UnauthorizedError("Email or password is incorrect.")

        if not verify_password(user.password_hash, password):
            user.failed_login_count += 1
            if user.failed_login_count >= MAX_FAILED_ATTEMPTS:
                user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
                user.failed_login_count = 0
            audit.record(
                self.session,
                action="auth.login",
                outcome=AuditOutcome.DENIED,
                actor_user_id=user.id,
                ip_address=context.ip_address,
                user_agent=context.user_agent,
                request_id=context.request_id,
                details={"reason": "bad_password"},
            )
            self.session.commit()
            raise UnauthorizedError("Email or password is incorrect.")

        memberships = self.users.memberships_for_user(user.id)
        if not memberships:
            raise ForbiddenError("This account has no organization membership.")

        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)

        user.failed_login_count = 0
        user.locked_until = None
        user.last_login_at = now

        organization = memberships[0].organization
        tokens = self._issue_tokens(user, organization.id, context)
        audit.record(
            self.session,
            action="auth.login",
            organization_id=organization.id,
            actor_user_id=user.id,
            ip_address=context.ip_address,
            user_agent=context.user_agent,
            request_id=context.request_id,
            details={"email": user.email},
        )
        self.session.commit()
        return user, organization, tokens

    # -- refresh -----------------------------------------------------------
    def refresh(
        self, *, refresh_token: str, context: RequestContext
    ) -> tuple[User, Organization, TokenPair]:
        token_hash = hash_refresh_token(refresh_token)
        stored = self.users.refresh_token_by_hash(token_hash)
        now = datetime.now(timezone.utc)

        if stored is None:
            raise UnauthorizedError("Session is no longer valid.")

        if stored.revoked_at is not None:
            # Reuse of a rotated token: assume the chain leaked.
            self.users.revoke_family(stored.user_id, stored.family_id, now=now)
            audit.record(
                self.session,
                action="auth.refresh_reuse",
                outcome=AuditOutcome.DENIED,
                actor_user_id=stored.user_id,
                ip_address=context.ip_address,
                user_agent=context.user_agent,
                request_id=context.request_id,
                details={"family_id": str(stored.family_id)},
            )
            self.session.commit()
            raise UnauthorizedError("Session is no longer valid.")

        if stored.expires_at <= now:
            raise UnauthorizedError("Session has expired.")

        user = self.users.by_id(stored.user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("Session is no longer valid.")

        memberships = self.users.memberships_for_user(user.id)
        if not memberships:
            raise ForbiddenError("This account has no organization membership.")

        organization = memberships[0].organization
        new_token, new_hash = generate_refresh_token()
        rotation = RefreshToken(
            user_id=user.id,
            token_hash=new_hash,
            family_id=stored.family_id,
            expires_at=refresh_expiry(self.settings),
            user_agent=context.user_agent,
            ip_address=context.ip_address,
        )
        self.session.add(rotation)
        self.session.flush()
        stored.revoked_at = now
        stored.replaced_by_id = rotation.id

        access_token, expires_at = create_access_token(
            user_id=user.id,
            organization_id=organization.id,
            session_id=stored.family_id,
            settings=self.settings,
        )
        self.session.commit()
        return (
            user,
            organization,
            TokenPair(
                access_token=access_token,
                refresh_token=new_token,
                expires_in=int((expires_at - now).total_seconds()),
                session_id=stored.family_id,
            ),
        )

    # -- logout ------------------------------------------------------------
    def logout(self, *, refresh_token: str, context: RequestContext) -> None:
        token_hash = hash_refresh_token(refresh_token)
        stored = self.users.refresh_token_by_hash(token_hash)
        if stored is None:
            # Logging out an unknown token is a no-op, not an error: it must not
            # become an oracle for which tokens exist.
            return
        now = datetime.now(timezone.utc)
        revoked = self.users.revoke_family(stored.user_id, stored.family_id, now=now)
        audit.record(
            self.session,
            action="auth.logout",
            actor_user_id=stored.user_id,
            ip_address=context.ip_address,
            user_agent=context.user_agent,
            request_id=context.request_id,
            details={"revoked": revoked},
        )
        self.session.commit()

    # -- password change ---------------------------------------------------
    def change_password(
        self,
        *,
        user: User,
        current_password: str,
        new_password: str,
        keep_family: uuid.UUID | None,
        context: RequestContext,
    ) -> None:
        if not verify_password(user.password_hash, current_password):
            audit.record(
                self.session,
                action="auth.password_change",
                outcome=AuditOutcome.DENIED,
                actor_user_id=user.id,
                ip_address=context.ip_address,
                request_id=context.request_id,
                details={"reason": "bad_current_password"},
            )
            self.session.commit()
            raise UnauthorizedError("Current password is incorrect.")

        try:
            validate_password_strength(
                new_password,
                email=user.email,
                min_length=self.settings.security.password_min_length,
            )
        except PasswordPolicyError as exc:
            raise BadRequestError(str(exc)) from exc

        user.password_hash = hash_password(new_password)
        user.password_changed_at = datetime.now(timezone.utc)
        revoked = self.users.revoke_all_for_user(
            user.id, now=datetime.now(timezone.utc), except_family=keep_family
        )
        audit.record(
            self.session,
            action="auth.password_change",
            actor_user_id=user.id,
            ip_address=context.ip_address,
            request_id=context.request_id,
            details={"revoked_sessions": revoked},
        )
        self.session.commit()

    # -- helpers -----------------------------------------------------------
    def _seed_roles(self, organization_id: uuid.UUID) -> dict[RoleName, Role]:
        from app.core.permissions import ROLE_TEMPLATES

        created: dict[RoleName, Role] = {}
        for role_name, (description, permissions) in ROLE_TEMPLATES.items():
            role = Role(
                organization_id=organization_id,
                name=role_name.value,
                description=description,
                permissions=list(permissions),
                is_system=True,
            )
            self.session.add(role)
            created[role_name] = role
        self.session.flush()
        return created

    def _issue_tokens(
        self, user: User, organization_id: uuid.UUID, context: RequestContext
    ) -> TokenPair:
        family_id = uuid.uuid4()
        refresh_token, token_hash = generate_refresh_token()
        self.session.add(
            RefreshToken(
                user_id=user.id,
                token_hash=token_hash,
                family_id=family_id,
                expires_at=refresh_expiry(self.settings),
                user_agent=context.user_agent,
                ip_address=context.ip_address,
            )
        )
        access_token, expires_at = create_access_token(
            user_id=user.id,
            organization_id=organization_id,
            session_id=family_id,
            settings=self.settings,
        )
        return TokenPair(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=int((expires_at - datetime.now(timezone.utc)).total_seconds()),
            session_id=family_id,
        )

    def principal_from_token(self, token: str) -> tuple[User, Membership]:
        try:
            claims = decode_access_token(token, self.settings)
        except TokenError as exc:
            raise UnauthorizedError("Authentication is required.") from exc

        user = self.users.by_id(claims.user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError("Authentication is required.")

        membership = self.users.membership(claims.organization_id, claims.user_id)
        if membership is None:
            raise ForbiddenError("You are not a member of this organization.")

        # A revoked session must stop working even though the JWT is still
        # cryptographically valid.
        family_tokens = self.session.query(RefreshToken).filter(
            RefreshToken.family_id == claims.session_id,
            RefreshToken.user_id == claims.user_id,
        )
        if not any(row.revoked_at is None for row in family_tokens):
            raise UnauthorizedError("Session has ended.")

        return user, membership

    def switch_organization(
        self, *, user: User, organization_id: uuid.UUID, context: RequestContext
    ) -> TokenPair:
        membership = self.users.membership(organization_id, user.id)
        if membership is None:
            raise ForbiddenError("You are not a member of this organization.")
        tokens = self._issue_tokens(user, organization_id, context)
        audit.record(
            self.session,
            action="auth.switch_organization",
            organization_id=organization_id,
            actor_user_id=user.id,
            ip_address=context.ip_address,
            request_id=context.request_id,
        )
        self.session.commit()
        return tokens

    def actor_type(self) -> ActorType:
        return ActorType.USER
