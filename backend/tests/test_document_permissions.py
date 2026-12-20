"""Document-level permissions.

A document with no grants inherits the tenant default. The first grant restricts
it, and from then on only the listed users and roles can see it. The filter runs
in SQL, so a restricted document does not appear in a list at all.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import Document
from app.db.repositories.documents import DocumentRepository
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, requires_db]


@pytest.fixture
def tenant(api: TestClient, register_org, add_member, db: Session):
    owner = register_org()
    analyst = add_member(owner["headers"], role="analyst")
    viewer = add_member(owner["headers"], role="viewer")

    organization_id = uuid.UUID(owner["body"]["organization"]["id"])
    document = Document(
        organization_id=organization_id,
        filename="master-services-agreement.pdf",
        content_type="application/pdf",
        byte_size=4096,
        sha256="c" * 64,
    )
    db.add(document)
    db.flush()

    return {
        "owner": owner,
        "analyst": analyst,
        "viewer": viewer,
        "organization_id": organization_id,
        "document": document,
    }


def _ids(api: TestClient, headers: dict[str, str]) -> dict[str, str]:
    return {role["name"]: role["id"] for role in api.get("/api/v1/roles", headers=headers).json()}


def test_document_without_grants_is_open_to_the_tenant(
    api: TestClient, tenant, db: Session
) -> None:
    response = api.get(
        f"/api/v1/documents/{tenant['document'].id}/permissions", headers=tenant["owner"]["headers"]
    )
    assert response.status_code == 200
    assert response.json()["restricted"] is False
    assert response.json()["grants"] == []


def test_restricting_to_a_role_hides_the_document_from_others(
    api: TestClient, tenant, db: Session
) -> None:
    roles = _ids(api, tenant["owner"]["headers"])
    put = api.put(
        f"/api/v1/documents/{tenant['document'].id}/permissions",
        headers=tenant["owner"]["headers"],
        json={
            "grants": [
                {"subject_type": "role", "subject_id": roles["analyst"], "permission": "write"}
            ]
        },
    )
    assert put.status_code == 200
    assert put.json()["restricted"] is True

    analyst_id = uuid.UUID(tenant["analyst"]["membership"]["user_id"])
    viewer_id = uuid.UUID(tenant["viewer"]["membership"]["user_id"])
    repository = DocumentRepository(db)

    visible_to_analyst = repository.visible_to(
        tenant["organization_id"], analyst_id, uuid.UUID(roles["analyst"])
    )
    visible_to_viewer = repository.visible_to(
        tenant["organization_id"], viewer_id, uuid.UUID(roles["viewer"])
    )
    assert tenant["document"] in visible_to_analyst
    assert tenant["document"] not in visible_to_viewer


def test_restricting_to_a_user_grants_only_that_user(api: TestClient, tenant, db: Session) -> None:
    roles = _ids(api, tenant["owner"]["headers"])
    analyst_user = tenant["analyst"]["membership"]["user_id"]

    api.put(
        f"/api/v1/documents/{tenant['document'].id}/permissions",
        headers=tenant["owner"]["headers"],
        json={
            "grants": [{"subject_type": "user", "subject_id": analyst_user, "permission": "read"}]
        },
    )

    repository = DocumentRepository(db)
    other_analyst_role = uuid.UUID(roles["analyst"])
    assert tenant["document"] in repository.visible_to(
        tenant["organization_id"], uuid.UUID(analyst_user), other_analyst_role
    )
    assert tenant["document"] not in repository.visible_to(
        tenant["organization_id"],
        uuid.UUID(tenant["viewer"]["membership"]["user_id"]),
        uuid.UUID(roles["viewer"]),
    )


def test_an_administrator_can_read_any_document_in_their_tenant(
    api: TestClient, tenant, db: Session
) -> None:
    """documents:manage bypasses document-level grants, but not the tenant filter."""
    roles = _ids(api, tenant["owner"]["headers"])
    api.put(
        f"/api/v1/documents/{tenant['document'].id}/permissions",
        headers=tenant["owner"]["headers"],
        json={
            "grants": [
                {"subject_type": "role", "subject_id": roles["analyst"], "permission": "read"}
            ]
        },
    )

    from app.core.permissions import granted_permissions
    from app.db.models.enums import DocumentPermissionLevel
    from app.services.tenancy.documents import DocumentAccessService
    from app.services.tenancy.service import Principal

    owner_membership = api.get("/api/v1/users", headers=tenant["owner"]["headers"]).json()["items"][
        0
    ]
    principal = Principal(
        user=type("U", (), {"id": uuid.UUID(owner_membership["user_id"])})(),
        membership=type("M", (), {"role_id": uuid.UUID(owner_membership["role"]["id"])})(),
        organization=type("O", (), {"id": tenant["organization_id"]})(),
        permissions=granted_permissions(["documents:manage"]),
    )
    assert DocumentAccessService(db).can(
        principal, tenant["document"], DocumentPermissionLevel.READ
    )


def test_clearing_grants_restores_the_tenant_default(api: TestClient, tenant, db: Session) -> None:
    roles = _ids(api, tenant["owner"]["headers"])
    api.put(
        f"/api/v1/documents/{tenant['document'].id}/permissions",
        headers=tenant["owner"]["headers"],
        json={
            "grants": [
                {"subject_type": "role", "subject_id": roles["viewer"], "permission": "read"}
            ]
        },
    )
    cleared = api.put(
        f"/api/v1/documents/{tenant['document'].id}/permissions",
        headers=tenant["owner"]["headers"],
        json={"grants": []},
    )
    assert cleared.status_code == 200
    assert cleared.json()["restricted"] is False
    assert cleared.json()["grants"] == []


def test_an_analyst_cannot_change_permissions(api: TestClient, tenant) -> None:
    response = api.put(
        f"/api/v1/documents/{tenant['document'].id}/permissions",
        headers=tenant["analyst"]["headers"],
        json={"grants": []},
    )
    assert response.status_code == 403


def test_permission_changes_are_audited(api: TestClient, tenant, db: Session) -> None:
    from sqlalchemy import select

    from app.db.models import AuditLog

    api.put(
        f"/api/v1/documents/{tenant['document'].id}/permissions",
        headers=tenant["owner"]["headers"],
        json={"grants": []},
    )
    rows = (
        db.execute(select(AuditLog).where(AuditLog.action == "document.permissions_replace"))
        .scalars()
        .all()
    )
    assert len(rows) == 1
    assert rows[0].organization_id == tenant["organization_id"]
    assert rows[0].resource_id == str(tenant["document"].id)
