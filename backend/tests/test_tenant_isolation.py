"""Cross-tenant isolation.

Two organizations are created with their own owners, members, roles and
documents. Every endpoint that takes an id is then called with the other tenant's
id. The expected answer is always 404: a caller must not be able to tell an
existing-but-foreign id from one that does not exist.

These tests are the reason the repository layer takes ``organization_id`` from
the principal instead of the request.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import Document
from tests.conftest import requires_db

pytestmark = [pytest.mark.integration, requires_db]


@pytest.fixture
def two_tenants(api: TestClient, register_org, add_member, db: Session):
    """Tenant A and tenant B, each with an owner, a member, a role and a document."""
    a = register_org(organization_name="Tenant A")
    b = register_org(organization_name="Tenant B")

    a_analyst = add_member(a["headers"], role="analyst")
    b_analyst = add_member(b["headers"], role="analyst")

    a_roles = {
        item["name"]: item["id"] for item in api.get("/api/v1/roles", headers=a["headers"]).json()
    }
    b_roles = {
        item["name"]: item["id"] for item in api.get("/api/v1/roles", headers=b["headers"]).json()
    }

    a_doc = Document(
        organization_id=uuid.UUID(a["body"]["organization"]["id"]),
        filename="tenant-a-contract.pdf",
        content_type="application/pdf",
        byte_size=1024,
        sha256="a" * 64,
    )
    b_doc = Document(
        organization_id=uuid.UUID(b["body"]["organization"]["id"]),
        filename="tenant-b-contract.pdf",
        content_type="application/pdf",
        byte_size=2048,
        sha256="b" * 64,
    )
    db.add_all([a_doc, b_doc])
    db.flush()

    return {
        "_session": db,
        "a": a,
        "b": b,
        "a_analyst": a_analyst,
        "b_analyst": b_analyst,
        "a_roles": a_roles,
        "b_roles": b_roles,
        "a_doc": a_doc,
        "b_doc": b_doc,
    }


def test_member_list_only_contains_own_tenant(api: TestClient, two_tenants) -> None:
    a, b = two_tenants["a"], two_tenants["b"]
    a_members = api.get("/api/v1/users", headers=a["headers"]).json()["items"]
    b_members = api.get("/api/v1/users", headers=b["headers"]).json()["items"]

    a_emails = {member["email"] for member in a_members}
    b_emails = {member["email"] for member in b_members}
    assert a["email"] in a_emails
    assert a["email"] not in b_emails
    assert b["email"] in b_emails
    assert b["email"] not in a_emails
    assert a_emails.isdisjoint(b_emails)


def test_reading_a_foreign_member_returns_404(api: TestClient, two_tenants) -> None:
    a = two_tenants["a"]
    foreign_membership = two_tenants["b_analyst"]["membership"]["id"]
    response = api.get(f"/api/v1/users/{foreign_membership}", headers=a["headers"])
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_updating_a_foreign_member_returns_404(api: TestClient, two_tenants) -> None:
    a = two_tenants["a"]
    foreign = two_tenants["b_analyst"]
    response = api.patch(
        f"/api/v1/users/{foreign['membership']['id']}",
        headers=a["headers"],
        json={"role_id": two_tenants["a_roles"]["viewer"]},
    )
    assert response.status_code == 404

    # And the foreign member is unchanged.
    check = api.get(
        f"/api/v1/users/{foreign['membership']['id']}", headers=two_tenants["b"]["headers"]
    )
    assert check.status_code == 200
    assert check.json()["role"]["name"] == "analyst"


def test_removing_a_foreign_member_returns_404(api: TestClient, two_tenants) -> None:
    a = two_tenants["a"]
    foreign = two_tenants["b_analyst"]
    assert (
        api.delete(f"/api/v1/users/{foreign['membership']['id']}", headers=a["headers"]).status_code
        == 404
    )
    assert (
        api.get(
            f"/api/v1/users/{foreign['membership']['id']}", headers=two_tenants["b"]["headers"]
        ).status_code
        == 200
    )


def test_role_list_only_contains_own_tenant(api: TestClient, two_tenants) -> None:
    a, b = two_tenants["a"], two_tenants["b"]
    a_role_ids = {role["id"] for role in api.get("/api/v1/roles", headers=a["headers"]).json()}
    b_role_ids = {role["id"] for role in api.get("/api/v1/roles", headers=b["headers"]).json()}
    assert a_role_ids.isdisjoint(b_role_ids)


def test_reading_or_changing_a_foreign_role_returns_404(api: TestClient, two_tenants) -> None:
    a = two_tenants["a"]
    foreign_role = two_tenants["b_roles"]["viewer"]

    assert api.get(f"/api/v1/roles/{foreign_role}", headers=a["headers"]).status_code == 404
    assert (
        api.patch(
            f"/api/v1/roles/{foreign_role}",
            headers=a["headers"],
            json={"permissions": ["documents:read", "documents:write"]},
        ).status_code
        == 404
    )
    assert api.delete(f"/api/v1/roles/{foreign_role}", headers=a["headers"]).status_code == 404

    # The foreign role still exists with its original permissions.
    intact = api.get(f"/api/v1/roles/{foreign_role}", headers=two_tenants["b"]["headers"]).json()
    assert intact["permissions"] == [
        "documents:read",
        "organization:read",
        "risks:read",
        "evaluation:read",
    ]


def test_foreign_document_permissions_are_not_visible(api: TestClient, two_tenants) -> None:
    a = two_tenants["a"]
    foreign_doc = str(two_tenants["b_doc"].id)
    response = api.get(f"/api/v1/documents/{foreign_doc}/permissions", headers=a["headers"])
    assert response.status_code == 404


def test_foreign_document_permissions_cannot_be_replaced(api: TestClient, two_tenants) -> None:
    a = two_tenants["a"]
    foreign_doc = str(two_tenants["b_doc"].id)
    response = api.put(
        f"/api/v1/documents/{foreign_doc}/permissions",
        headers=a["headers"],
        json={"grants": []},
    )
    assert response.status_code == 404


def test_foreign_document_is_not_returned_by_a_visibility_query(two_tenants, db: Session) -> None:
    """The repository filter is SQL, so a foreign row never comes back at all."""
    from app.db.repositories.documents import DocumentRepository

    a_org = uuid.UUID(two_tenants["a"]["body"]["organization"]["id"])
    a_user = uuid.UUID(two_tenants["a"]["body"]["user"]["id"])
    a_role = uuid.UUID(two_tenants["a_roles"]["owner"])

    visible = DocumentRepository(db).visible_to(a_org, a_user, a_role)
    filenames = {document.filename for document in visible}
    assert "tenant-a-contract.pdf" in filenames
    assert "tenant-b-contract.pdf" not in filenames


def test_organization_endpoints_ignore_any_foreign_identifier(api: TestClient, two_tenants) -> None:
    """There is no /organizations/{id}; the token decides which tenant is read."""
    a, b = two_tenants["a"], two_tenants["b"]
    a_org = api.get("/api/v1/organizations/current", headers=a["headers"]).json()
    b_org = api.get("/api/v1/organizations/current", headers=b["headers"]).json()
    assert a_org["id"] != b_org["id"]
    assert a_org["id"] == a["body"]["organization"]["id"]

    # Passing the other tenant's id as a query parameter changes nothing.
    response = api.get(
        f"/api/v1/organizations/current?organization_id={b_org['id']}", headers=a["headers"]
    )
    assert response.json()["id"] == a_org["id"]


def test_a_member_cannot_reach_another_tenants_data_with_their_own_token(
    api: TestClient, two_tenants
) -> None:
    b_analyst = two_tenants["b_analyst"]
    a_members = api.get("/api/v1/users", headers=two_tenants["a"]["headers"]).json()["items"]
    a_emails = {member["email"] for member in a_members}

    # The B analyst has no users:read permission at all, so the request is
    # refused before any data is touched.
    assert api.get("/api/v1/users", headers=b_analyst["headers"]).status_code == 403

    # Even with the permission, they would only ever see their own tenant.
    b_roles = two_tenants["b_roles"]
    api.patch(
        f"/api/v1/roles/{b_roles['analyst']}",
        headers=two_tenants["b"]["headers"],
        json={"permissions": ["documents:read", "users:read"]},
    )
    visible = api.get("/api/v1/users", headers=b_analyst["headers"])
    assert visible.status_code == 200
    assert {member["email"] for member in visible.json()["items"]}.isdisjoint(a_emails)


def test_audit_log_only_shows_the_callers_organization(api: TestClient, two_tenants) -> None:
    """Registration itself writes audit rows, so both tenants have some."""
    a, b = two_tenants["a"], two_tenants["b"]

    a_logs = api.get("/api/v1/audit/logs", headers=a["headers"])
    assert a_logs.status_code == 200
    a_entries = a_logs.json()["items"]
    assert a_entries, "registration should have produced audit entries"
    assert all(
        entry["action"].startswith(("auth.", "user.", "role.", "organization."))
        for entry in a_entries
    )

    # The other tenant's owner id never appears in A's log.
    b_user_id = b["body"]["user"]["id"]
    assert all(entry["actor_user_id"] != b_user_id for entry in a_entries)


def test_audit_log_requires_the_permission(api: TestClient, two_tenants) -> None:
    assert (
        api.get("/api/v1/audit/logs", headers=two_tenants["a_analyst"]["headers"]).status_code
        == 403
    )


def test_document_content_endpoints_are_tenant_scoped(api: TestClient, two_tenants) -> None:
    """Pages, chunks, delete and reprocess all refuse a foreign document id."""
    a = two_tenants["a"]
    foreign = str(two_tenants["b_doc"].id)

    assert api.get(f"/api/v1/documents/{foreign}", headers=a["headers"]).status_code == 404
    assert api.get(f"/api/v1/documents/{foreign}/pages", headers=a["headers"]).status_code == 404
    assert api.get(f"/api/v1/documents/{foreign}/chunks", headers=a["headers"]).status_code == 404
    assert (
        api.post(f"/api/v1/documents/{foreign}/reprocess", headers=a["headers"]).status_code == 404
    )
    assert api.delete(f"/api/v1/documents/{foreign}", headers=a["headers"]).status_code == 404

    # The other tenant's document still exists and is readable by its owner.
    assert (
        api.get(f"/api/v1/documents/{foreign}", headers=two_tenants["b"]["headers"]).status_code
        == 200
    )


def test_ingestion_jobs_are_tenant_scoped(api: TestClient, two_tenants) -> None:
    from app.db.models import IngestionJob

    b_doc = two_tenants["b_doc"]
    job = IngestionJob(
        organization_id=b_doc.organization_id,
        document_id=b_doc.id,
        attempt=1,
    )
    session = two_tenants["_session"]
    session.add(job)
    session.flush()

    a = two_tenants["a"]
    assert api.get(f"/api/v1/ingestion/jobs/{job.id}", headers=a["headers"]).status_code == 404
    assert (
        api.post(f"/api/v1/ingestion/jobs/{job.id}/retry", headers=a["headers"]).status_code == 404
    )

    listed = api.get("/api/v1/ingestion/jobs", headers=a["headers"]).json()
    assert all(item["id"] != str(job.id) for item in listed["items"])

    assert (
        api.get(f"/api/v1/ingestion/jobs/{job.id}", headers=two_tenants["b"]["headers"]).status_code
        == 200
    )


def test_document_lists_only_show_the_callers_tenant(api: TestClient, two_tenants) -> None:
    a, b = two_tenants["a"], two_tenants["b"]
    a_docs = api.get("/api/v1/documents", headers=a["headers"]).json()["items"]
    b_docs = api.get("/api/v1/documents", headers=b["headers"]).json()["items"]
    assert {doc["id"] for doc in a_docs}.isdisjoint({doc["id"] for doc in b_docs})
    assert any(doc["filename"] == "tenant-a-contract.pdf" for doc in a_docs)
    assert any(doc["filename"] == "tenant-b-contract.pdf" for doc in b_docs)
