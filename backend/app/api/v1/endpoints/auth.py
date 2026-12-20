"""Authentication endpoints.

Every response that carries tokens also carries the caller's role and the
permissions it grants, so the interface never has to guess what to show.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import (
    get_app_settings,
    get_auth_service,
    get_principal,
    get_tenancy_service,
)
from app.core.config import Settings
from app.core.errors import RateLimitedError
from app.core.rate_limit import get_rate_limiter
from app.db.models import Organization, User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    MembershipSummary,
    MeResponse,
    OrganizationSummary,
    RefreshRequest,
    RegisterRequest,
    SwitchOrganizationRequest,
    TokenResponse,
    UserSummary,
)
from app.services.auth.service import AuthService, RequestContext, TokenPair
from app.services.tenancy.service import Principal, TenancyService

router = APIRouter(prefix="/auth", tags=["auth"])


def _context(request: Request) -> RequestContext:
    forwarded = request.headers.get("x-forwarded-for")
    client = (
        forwarded.split(",")[0].strip()
        if forwarded
        else (request.client.host if request.client else None)
    )
    return RequestContext(
        ip_address=client,
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )


def _enforce_rate_limit(request: Request, *, scope: str, identity: str, limit: int) -> None:
    key = f"ratelimit:{scope}:{identity}"
    result = get_rate_limiter().hit(key, limit=limit, window_seconds=60)
    if not result.allowed:
        raise RateLimitedError(
            "Too many attempts. Try again shortly.",
            headers={"Retry-After": str(result.retry_after_seconds)},
            details=[{"field": "retry_after", "reason": str(result.retry_after_seconds)}],
        )


def _token_response(
    pair: TokenPair,
    user: User,
    organization: Organization,
    tenancy: TenancyService,
    membership_permissions: list[str],
    role: str,
) -> TokenResponse:
    return TokenResponse(
        access_token=pair.access_token,
        refresh_token=pair.refresh_token,
        expires_in=pair.expires_in,
        user=UserSummary.model_validate(user),
        organization=OrganizationSummary.model_validate(organization),
        role=role,
        permissions=membership_permissions,
    )


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an organization and its first owner",
)
def register(
    payload: RegisterRequest,
    request: Request,
    auth: AuthService = Depends(get_auth_service),
    tenancy: TenancyService = Depends(get_tenancy_service),
    settings: Settings = Depends(get_app_settings),
) -> TokenResponse:
    _enforce_rate_limit(
        request, scope="register", identity=_context(request).ip_address or "unknown", limit=10
    )
    user, organization, tokens = auth.register(
        organization_name=payload.organization_name,
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        context=_context(request),
    )
    membership = auth.users.membership(organization.id, user.id)
    assert membership is not None  # created in the same transaction
    principal = tenancy.build_principal(user, membership)
    return _token_response(
        tokens, user, organization, tenancy, sorted(principal.permissions), principal.role_name
    )


@router.post("/login", response_model=TokenResponse, summary="Sign in")
def login(
    payload: LoginRequest,
    request: Request,
    auth: AuthService = Depends(get_auth_service),
    tenancy: TenancyService = Depends(get_tenancy_service),
    settings: Settings = Depends(get_app_settings),
) -> TokenResponse:
    context = _context(request)
    _enforce_rate_limit(
        request,
        scope="login",
        identity=f"{payload.email.lower()}",
        limit=settings.security.login_rate_limit_per_minute,
    )
    _enforce_rate_limit(
        request,
        scope="login-ip",
        identity=context.ip_address or "unknown",
        limit=settings.security.login_rate_limit_per_minute * 4,
    )
    user, organization, tokens = auth.login(
        email=payload.email, password=payload.password, context=context
    )
    membership = auth.users.membership(organization.id, user.id)
    assert membership is not None
    principal = tenancy.build_principal(user, membership)
    return _token_response(
        tokens, user, organization, tenancy, sorted(principal.permissions), principal.role_name
    )


@router.post("/refresh", response_model=TokenResponse, summary="Rotate the refresh token")
def refresh(
    payload: RefreshRequest,
    request: Request,
    auth: AuthService = Depends(get_auth_service),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> TokenResponse:
    user, organization, tokens = auth.refresh(
        refresh_token=payload.refresh_token, context=_context(request)
    )
    membership = auth.users.membership(organization.id, user.id)
    assert membership is not None
    principal = tenancy.build_principal(user, membership)
    return _token_response(
        tokens, user, organization, tenancy, sorted(principal.permissions), principal.role_name
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke the session",
)
def logout(
    payload: LogoutRequest,
    request: Request,
    auth: AuthService = Depends(get_auth_service),
) -> Response:
    auth.logout(refresh_token=payload.refresh_token, context=_context(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=MeResponse, summary="Current user, organization and permissions")
def me(
    principal: Principal = Depends(get_principal),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> MeResponse:
    memberships = tenancy.users.memberships_for_user(principal.user_id)
    return MeResponse(
        user=UserSummary.model_validate(principal.user),
        organization=OrganizationSummary.model_validate(principal.organization),
        role=principal.role_name,
        permissions=sorted(principal.permissions),
        memberships=[
            MembershipSummary(
                organization=OrganizationSummary.model_validate(membership.organization),
                role=membership.role.name,
                permissions=sorted(membership.role.permissions),
            )
            for membership in memberships
        ],
    )


@router.post(
    "/password/change",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Change the password and end other sessions",
)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    principal: Principal = Depends(get_principal),
    auth: AuthService = Depends(get_auth_service),
) -> Response:
    auth.change_password(
        user=principal.user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        keep_family=principal.session_id,
        context=_context(request),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/switch-organization",
    response_model=TokenResponse,
    summary="Issue tokens for another organization the caller belongs to",
)
def switch_organization(
    payload: SwitchOrganizationRequest,
    request: Request,
    principal: Principal = Depends(get_principal),
    auth: AuthService = Depends(get_auth_service),
    tenancy: TenancyService = Depends(get_tenancy_service),
) -> TokenResponse:
    tokens = auth.switch_organization(
        user=principal.user, organization_id=payload.organization_id, context=_context(request)
    )
    membership = auth.users.membership(payload.organization_id, principal.user_id)
    assert membership is not None
    new_principal = tenancy.build_principal(principal.user, membership)
    return _token_response(
        tokens,
        principal.user,
        new_principal.organization,
        tenancy,
        sorted(new_principal.permissions),
        new_principal.role_name,
    )
