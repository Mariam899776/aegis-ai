"""Shared FastAPI dependencies: settings, database session, principal, permissions."""

from __future__ import annotations

from collections.abc import Callable, Generator

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.services.auth.service import AuthService
from app.services.tenancy.service import Principal, TenancyService

bearer_scheme = HTTPBearer(auto_error=False, description="JWT access token")


def get_app_settings(request: Request) -> Settings:
    """Settings bound to the running application.

    Endpoints must use this rather than the process-wide ``get_settings()`` so
    that a test, a worker or a second app instance can run with its own
    configuration without mutating global state.
    """
    return request.app.state.settings


def get_session(request: Request) -> Generator[Session, None, None]:
    """A session bound to this application instance's engine.

    Using the app's factory rather than a process-wide one keeps a test, a
    worker or a second instance from sharing an engine built for another
    configuration.
    """
    session = request.app.state.session_factory()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_auth_service(
    session: Session = Depends(get_session), settings: Settings = Depends(get_app_settings)
) -> AuthService:
    return AuthService(session, settings)


def get_tenancy_service(
    session: Session = Depends(get_session), settings: Settings = Depends(get_app_settings)
) -> TenancyService:
    return TenancyService(session, settings)


def get_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_app_settings),
) -> Principal:
    """Resolve the caller from the access token.

    Permissions are read from the database on every request, so a role change
    takes effect immediately instead of waiting for the access token to expire.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Authentication is required.")

    auth = AuthService(session, settings)
    user, membership = auth.principal_from_token(credentials.credentials)

    tenancy = TenancyService(session, settings)
    principal = tenancy.build_principal(user, membership)
    client = request.client.host if request.client else None
    return Principal(
        user=principal.user,
        membership=principal.membership,
        organization=principal.organization,
        permissions=principal.permissions,
        session_id=None,
        request_id=getattr(request.state, "request_id", None),
        ip_address=request.headers.get("x-forwarded-for", client or "")[:64] or None,
    )


def require_permissions(*permissions: str) -> Callable[..., Principal]:
    """Dependency factory: the caller must hold every listed permission.

    Used as ``principal: Principal = Depends(require_permissions("users:write"))``
    so the check cannot be forgotten in the handler body.
    """

    def _dependency(principal: Principal = Depends(get_principal)) -> Principal:
        missing = [permission for permission in permissions if not principal.can(permission)]
        if missing:
            raise ForbiddenError(
                f"This action requires the {missing[0]} permission.",
                details=[{"field": "permission", "reason": permission} for permission in missing],
            )
        return principal

    return _dependency
