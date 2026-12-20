"""Role-based access control at the API boundary."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, requires_db]


def test_viewer_reads_content_but_not_administration(
    api: TestClient, register_org, add_member
) -> None:
    owner = register_org()
    viewer = add_member(owner["headers"], role="viewer")

    # A viewer may read the organization and the content it holds...
    assert api.get("/api/v1/organizations/current", headers=viewer["headers"]).status_code == 200
    # ...but the member list and the role table are administration, not content.
    assert api.get("/api/v1/users", headers=viewer["headers"]).status_code == 403
    assert api.get("/api/v1/roles", headers=viewer["headers"]).status_code == 403

    denied = api.post(
        "/api/v1/users",
        headers=viewer["headers"],
        json={
            "email": f"sneaky-{uuid.uuid4().hex[:6]}@example.com",
            "full_name": "Sneaky",
            "password": "a-long-passphrase-12",
            "role_id": viewer["role_id"],
        },
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"


def test_analyst_cannot_manage_people_or_roles(api: TestClient, register_org, add_member) -> None:
    owner = register_org()
    analyst = add_member(owner["headers"], role="analyst")

    assert api.get("/api/v1/users", headers=analyst["headers"]).status_code == 403
    assert api.get("/api/v1/roles", headers=analyst["headers"]).status_code == 403
    assert (
        api.post(
            "/api/v1/roles",
            headers=analyst["headers"],
            json={"name": "custom", "permissions": ["documents:read"]},
        ).status_code
        == 403
    )


def test_admin_can_create_members_and_roles(api: TestClient, register_org, add_member) -> None:
    owner = register_org()
    admin = add_member(owner["headers"], role="admin")

    created = api.post(
        "/api/v1/roles",
        headers=admin["headers"],
        json={"name": "auditor", "description": "Reads audits", "permissions": ["audit:read"]},
    )
    assert created.status_code == 201
    role_id = created.json()["id"]

    member = api.post(
        "/api/v1/users",
        headers=admin["headers"],
        json={
            "email": f"auditor-{uuid.uuid4().hex[:6]}@example.com",
            "full_name": "Auditor",
            "password": "a-long-passphrase-12",
            "role_id": role_id,
        },
    )
    assert member.status_code == 201
    assert member.json()["role"]["name"] == "auditor"


def test_role_change_takes_effect_on_the_next_request(
    api: TestClient, register_org, add_member
) -> None:
    """Permissions are resolved per request, so a demotion is immediate."""
    owner = register_org()
    analyst = add_member(owner["headers"], role="analyst")
    assert api.get("/api/v1/users", headers=analyst["headers"]).status_code == 403

    roles = {
        item["name"]: item["id"]
        for item in api.get("/api/v1/roles", headers=owner["headers"]).json()
    }
    promoted = api.patch(
        f"/api/v1/users/{analyst['membership']['id']}",
        headers=owner["headers"],
        json={"role_id": roles["admin"]},
    )
    assert promoted.status_code == 200
    assert api.get("/api/v1/users", headers=analyst["headers"]).status_code == 200


def test_last_owner_cannot_be_demoted(api: TestClient, register_org) -> None:
    owner = register_org()
    roles = {
        item["name"]: item["id"]
        for item in api.get("/api/v1/roles", headers=owner["headers"]).json()
    }
    members = api.get("/api/v1/users", headers=owner["headers"]).json()["items"]
    owner_membership = next(item for item in members if item["role"]["name"] == "owner")

    response = api.patch(
        f"/api/v1/users/{owner_membership['id']}",
        headers=owner["headers"],
        json={"role_id": roles["viewer"]},
    )
    assert response.status_code == 409
    assert "at least one owner" in response.json()["error"]["message"]


def test_system_roles_cannot_be_deleted_or_renamed(api: TestClient, register_org) -> None:
    owner = register_org()
    roles = api.get("/api/v1/roles", headers=owner["headers"]).json()
    viewer_role = next(item for item in roles if item["name"] == "viewer")

    assert (
        api.delete(f"/api/v1/roles/{viewer_role['id']}", headers=owner["headers"]).status_code
        == 409
    )
    assert (
        api.patch(
            f"/api/v1/roles/{viewer_role['id']}",
            headers=owner["headers"],
            json={"name": "renamed"},
        ).status_code
        == 409
    )


def test_role_with_members_cannot_be_deleted(api: TestClient, register_org, add_member) -> None:
    owner = register_org()
    created = api.post(
        "/api/v1/roles",
        headers=owner["headers"],
        json={"name": "temp", "permissions": ["documents:read"]},
    ).json()
    api.post(
        "/api/v1/users",
        headers=owner["headers"],
        json={
            "email": f"temp-{uuid.uuid4().hex[:6]}@example.com",
            "full_name": "Temp",
            "password": "a-long-passphrase-12",
            "role_id": created["id"],
        },
    )
    response = api.delete(f"/api/v1/roles/{created['id']}", headers=owner["headers"])
    assert response.status_code == 409
    assert "Reassign" in response.json()["error"]["message"]


def test_owner_role_must_keep_full_permissions(api: TestClient, register_org) -> None:
    owner = register_org()
    roles = api.get("/api/v1/roles", headers=owner["headers"]).json()
    owner_role = next(item for item in roles if item["name"] == "owner")
    response = api.patch(
        f"/api/v1/roles/{owner_role['id']}",
        headers=owner["headers"],
        json={"permissions": ["documents:read"]},
    )
    assert response.status_code == 409


def test_unknown_permission_is_refused(api: TestClient, register_org) -> None:
    owner = register_org()
    response = api.post(
        "/api/v1/roles",
        headers=owner["headers"],
        json={"name": "broken", "permissions": ["documents:explode"]},
    )
    assert response.status_code == 409
    assert "Unknown permission" in response.json()["error"]["message"]
