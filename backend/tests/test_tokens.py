"""JWT access tokens and opaque refresh tokens."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.core.config import Environment, Settings
from app.services.auth.tokens import (
    TokenError,
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_refresh_token,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def token_settings() -> Settings:
    return Settings(
        environment=Environment.TEST,
        security={"jwt_secret": "unit-test-secret-value-long-enough-for-hs256"},  # type: ignore[arg-type]
    )


def test_access_token_roundtrip(token_settings: Settings) -> None:
    user_id, org_id, session_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    token, expires_at = create_access_token(
        user_id=user_id, organization_id=org_id, session_id=session_id, settings=token_settings
    )
    claims = decode_access_token(token, token_settings)
    assert claims.user_id == user_id
    assert claims.organization_id == org_id
    assert claims.session_id == session_id
    assert claims.expires_at == expires_at.replace(
        microsecond=0
    ) or claims.expires_at > datetime.now(timezone.utc)


def test_expired_token_is_rejected(token_settings: Settings) -> None:
    secret = token_settings.security.jwt_secret.get_secret_value()
    expired = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "org": str(uuid.uuid4()),
            "sid": str(uuid.uuid4()),
            "typ": "access",
            "exp": int((datetime.now(timezone.utc) - timedelta(minutes=1)).timestamp()),
        },
        secret,
        algorithm="HS256",
    )
    with pytest.raises(TokenError, match="expired"):
        decode_access_token(expired, token_settings)


def test_token_signed_with_another_secret_is_rejected(token_settings: Settings) -> None:
    forged = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "org": str(uuid.uuid4()),
            "sid": str(uuid.uuid4()),
            "typ": "access",
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp()),
        },
        "a-different-secret-that-is-also-long-enough",
        algorithm="HS256",
    )
    with pytest.raises(TokenError, match="invalid"):
        decode_access_token(forged, token_settings)


def test_wrong_token_type_is_rejected(token_settings: Settings) -> None:
    secret = token_settings.security.jwt_secret.get_secret_value()
    wrong = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "org": str(uuid.uuid4()),
            "sid": str(uuid.uuid4()),
            "typ": "refresh",
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp()),
        },
        secret,
        algorithm="HS256",
    )
    with pytest.raises(TokenError, match="wrong token type"):
        decode_access_token(wrong, token_settings)


def test_refresh_tokens_are_unique_and_only_the_hash_is_derivable() -> None:
    first, first_hash = generate_refresh_token()
    second, second_hash = generate_refresh_token()
    assert first != second
    assert first_hash != second_hash
    assert len(first_hash) == 64
    assert hash_refresh_token(first) == first_hash
    assert first not in first_hash
