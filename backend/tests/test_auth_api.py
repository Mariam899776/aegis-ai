"""Authentication endpoints against a real database."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.conftest import bearer, requires_db

pytestmark = [pytest.mark.integration, requires_db]


def test_register_creates_an_organization_with_an_owner(api: TestClient, register_org) -> None:
    session = register_org()
    body = session["body"]
    assert body["role"] == "owner"
    assert "users:write" in body["permissions"]
    assert "documents:manage" in body["permissions"]
    assert body["user"]["email"].startswith("owner-")
    assert body["organization"]["name"].startswith("Northwind Industrial Group")
    assert body["token_type"] == "bearer"
    assert body["expires_in"] > 0


def test_register_rejects_a_duplicate_email(api: TestClient, register_org) -> None:
    session = register_org(email="duplicate@example.com")
    response = api.post(
        "/api/v1/auth/register",
        json={
            "organization_name": "Second Org",
            "full_name": "Someone Else",
            "email": "duplicate@example.com",
            "password": "another-long-passphrase-1",
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"
    assert session["body"]["user"]["email"] == "duplicate@example.com"


def test_register_rejects_a_password_below_the_schema_minimum(api: TestClient) -> None:
    response = api.post(
        "/api/v1/auth/register",
        json={
            "organization_name": "Weak Password Co",
            "full_name": "Mariam Shebl",
            "email": "weak@example.com",
            "password": "password123",
        },
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_register_rejects_a_long_but_common_password(api: TestClient) -> None:
    """Twelve characters is not the same as acceptable: the policy list still applies."""
    response = api.post(
        "/api/v1/auth/register",
        json={
            "organization_name": "Weak Password Co",
            "full_name": "Mariam Shebl",
            "email": "weak2@example.com",
            "password": "password1234",
        },
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_request"
    assert "common" in response.json()["error"]["message"].lower()


def test_login_returns_tokens_and_permissions(api: TestClient, register_org) -> None:
    session = register_org()
    response = api.post(
        "/api/v1/auth/login", json={"email": session["email"], "password": session["password"]}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "owner"
    assert body["user"]["email"] == session["email"]


def test_wrong_password_and_unknown_email_are_indistinguishable(
    api: TestClient, register_org
) -> None:
    session = register_org()
    wrong = api.post(
        "/api/v1/auth/login", json={"email": session["email"], "password": "wrong-password-123"}
    )
    unknown = api.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "wrong-password-123"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert wrong.json()["error"]["code"] == unknown.json()["error"]["code"]


def test_account_locks_after_five_failures(api: TestClient, register_org) -> None:
    """Lockout is separate from the per-minute rate limit, so the limiter is reset
    between attempts to observe the lock itself."""
    from app.core.rate_limit import InMemoryRateLimiter, set_rate_limiter

    session = register_org()
    for _ in range(5):
        api.post(
            "/api/v1/auth/login", json={"email": session["email"], "password": "bad-password-1"}
        )
        set_rate_limiter(InMemoryRateLimiter())

    locked = api.post(
        "/api/v1/auth/login", json={"email": session["email"], "password": session["password"]}
    )
    assert locked.status_code == 401
    assert "locked" in locked.json()["error"]["message"].lower()


def test_login_rate_limit_returns_429_with_retry_after(api: TestClient, register_org) -> None:
    session = register_org()
    responses = [
        api.post(
            "/api/v1/auth/login", json={"email": session["email"], "password": "bad-password-1"}
        )
        for _ in range(7)
    ]
    limited = [response for response in responses if response.status_code == 429]
    assert limited, "the login endpoint should rate limit repeated attempts"
    assert limited[0].headers.get("Retry-After")
    assert limited[0].json()["error"]["code"] == "rate_limited"


def test_refresh_rotates_and_the_old_token_stops_working(api: TestClient, register_org) -> None:
    session = register_org()
    first = api.post("/api/v1/auth/refresh", json={"refresh_token": session["refresh"]})
    assert first.status_code == 200
    rotated = first.json()["refresh_token"]
    assert rotated != session["refresh"]

    replay = api.post("/api/v1/auth/refresh", json={"refresh_token": session["refresh"]})
    assert replay.status_code == 401

    # Reuse is treated as a leaked chain, so the rotated token is dead too.
    after_reuse = api.post("/api/v1/auth/refresh", json={"refresh_token": rotated})
    assert after_reuse.status_code == 401


def test_logout_revokes_the_session_and_the_access_token(api: TestClient, register_org) -> None:
    session = register_org()
    headers = session["headers"]
    assert api.get("/api/v1/auth/me", headers=headers).status_code == 200

    logout = api.post("/api/v1/auth/logout", json={"refresh_token": session["refresh"]})
    assert logout.status_code == 204

    assert api.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert (
        api.post("/api/v1/auth/refresh", json={"refresh_token": session["refresh"]}).status_code
        == 401
    )


def test_me_reports_organization_role_and_memberships(api: TestClient, register_org) -> None:
    session = register_org()
    response = api.get("/api/v1/auth/me", headers=session["headers"])
    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "owner"
    assert len(body["memberships"]) == 1
    assert body["memberships"][0]["organization"]["id"] == body["organization"]["id"]


def test_missing_or_malformed_token_is_rejected(api: TestClient) -> None:
    assert api.get("/api/v1/auth/me").status_code == 401
    assert api.get("/api/v1/auth/me", headers=bearer("not-a-token")).status_code == 401


def test_password_change_ends_other_sessions(api: TestClient, register_org) -> None:
    session = register_org()
    other = api.post(
        "/api/v1/auth/login", json={"email": session["email"], "password": session["password"]}
    ).json()

    changed = api.post(
        "/api/v1/auth/password/change",
        headers=session["headers"],
        json={
            "current_password": session["password"],
            "new_password": "a-brand-new-passphrase-7",
        },
    )
    assert changed.status_code == 204

    # The other session's refresh token is dead and its access token no longer works.
    assert (
        api.post("/api/v1/auth/refresh", json={"refresh_token": other["refresh_token"]}).status_code
        == 401
    )
    assert api.get("/api/v1/auth/me", headers=bearer(other["access_token"])).status_code == 401

    # The new password works, the old one does not.
    assert (
        api.post(
            "/api/v1/auth/login",
            json={"email": session["email"], "password": "a-brand-new-passphrase-7"},
        ).status_code
        == 200
    )
    assert (
        api.post(
            "/api/v1/auth/login", json={"email": session["email"], "password": session["password"]}
        ).status_code
        == 401
    )


def test_switching_to_a_foreign_organization_is_refused(api: TestClient, register_org) -> None:
    import uuid

    session = register_org()
    response = api.post(
        "/api/v1/auth/switch-organization",
        headers=session["headers"],
        json={"organization_id": str(uuid.uuid4())},
    )
    assert response.status_code == 403
