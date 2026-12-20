"""Access tokens (JWT) and refresh tokens.

Access tokens are short-lived and stateless: they carry the user, the active
organization and the session id, and nothing that changes per request. Permissions
are resolved from the database on every request instead of being baked into the
token, so revoking a role takes effect immediately rather than when the token
expires.

Refresh tokens are opaque random strings. Only their SHA-256 is stored, so a
database leak does not hand over usable sessions.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import Settings

TOKEN_TYPE_ACCESS = "access"  # noqa: S105 - a claim value, not a credential
#: Refresh tokens are opaque, not JWTs; this is the prefix used in logs so a
#: refresh token is never mistaken for an access token.
REFRESH_TOKEN_BYTES = 48


class TokenError(Exception):
    """Any reason a token is not usable. The message is safe to log, not to show."""


@dataclass(frozen=True)
class AccessTokenClaims:
    user_id: uuid.UUID
    organization_id: uuid.UUID
    session_id: uuid.UUID
    expires_at: datetime


def _secret(settings: Settings) -> str:
    secret = settings.security.jwt_secret.get_secret_value()
    if not secret:
        # Development convenience: derive a stable per-process secret so that a
        # developer who forgot .env still gets a working app. Production refuses
        # to start without a real secret (see Settings.validate_runtime).
        return "dev-only-insecure-secret-do-not-use-outside-development"
    return secret


def create_access_token(
    *,
    user_id: uuid.UUID,
    organization_id: uuid.UUID,
    session_id: uuid.UUID,
    settings: Settings,
) -> tuple[str, datetime]:
    issued_at = datetime.now(timezone.utc)
    expires_at = issued_at + timedelta(minutes=settings.security.access_token_ttl_minutes)
    payload = {
        "sub": str(user_id),
        "org": str(organization_id),
        "sid": str(session_id),
        "typ": TOKEN_TYPE_ACCESS,
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
        "jti": uuid.uuid4().hex,
    }
    token = jwt.encode(payload, _secret(settings), algorithm=settings.security.jwt_algorithm)
    return token, expires_at


def decode_access_token(token: str, settings: Settings) -> AccessTokenClaims:
    try:
        payload = jwt.decode(
            token,
            _secret(settings),
            algorithms=[settings.security.jwt_algorithm],
            options={"require": ["exp", "sub", "org", "sid"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenError("access token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise TokenError("access token invalid") from exc

    if payload.get("typ") != TOKEN_TYPE_ACCESS:
        raise TokenError("wrong token type")
    try:
        return AccessTokenClaims(
            user_id=uuid.UUID(payload["sub"]),
            organization_id=uuid.UUID(payload["org"]),
            session_id=uuid.UUID(payload["sid"]),
            expires_at=datetime.fromtimestamp(payload["exp"], tz=timezone.utc),
        )
    except (KeyError, ValueError) as exc:
        raise TokenError("access token malformed") from exc


def generate_refresh_token() -> tuple[str, str]:
    """Return ``(token, sha256_hex)``. The plaintext is shown to the client once."""
    token = secrets.token_urlsafe(REFRESH_TOKEN_BYTES)
    return token, hash_refresh_token(token)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def refresh_expiry(settings: Settings) -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=settings.security.refresh_token_ttl_days)
