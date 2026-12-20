"""Permission expansion and the seeded role templates."""

from __future__ import annotations

import pytest

from app.core.permissions import (
    ROLE_TEMPLATES,
    VALID_PERMISSIONS,
    granted_permissions,
    is_valid_permission,
)
from app.db.models import RoleName

pytestmark = pytest.mark.unit


def test_owner_wildcard_grants_everything() -> None:
    assert granted_permissions(["*"]) == VALID_PERMISSIONS


def test_namespace_wildcard_expands_only_that_namespace() -> None:
    granted = granted_permissions(["documents:*"])
    assert "documents:read" in granted
    assert "documents:manage" in granted
    assert "users:write" not in granted


def test_unknown_permissions_grant_nothing() -> None:
    assert granted_permissions(["not:a:permission"]) == frozenset()


def test_permission_validation() -> None:
    assert is_valid_permission("documents:read")
    assert is_valid_permission("documents:*")
    assert is_valid_permission("*")
    assert not is_valid_permission("documents:explode")
    assert not is_valid_permission("nonsense:*")


@pytest.mark.parametrize("role", list(RoleName))
def test_every_seeded_role_has_valid_permissions(role: RoleName) -> None:
    description, permissions = ROLE_TEMPLATES[role]
    assert description
    assert permissions
    assert all(is_valid_permission(value) for value in permissions)


def test_viewer_cannot_write_and_analyst_cannot_manage_users() -> None:
    viewer = granted_permissions(ROLE_TEMPLATES[RoleName.VIEWER][1])
    analyst = granted_permissions(ROLE_TEMPLATES[RoleName.ANALYST][1])
    assert "documents:read" in viewer
    assert "documents:write" not in viewer
    assert "documents:write" in analyst
    assert "users:write" not in analyst
