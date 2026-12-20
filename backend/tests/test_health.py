"""Health and readiness contracts.

``/health/live`` must not depend on anything external. ``/health/ready`` must
report each dependency separately, return 503 when a dependency the mode relies
on is unavailable, and never report a backend as healthy without probing it.

The database probe is patched in these tests so they assert the same behaviour
whether or not a PostgreSQL server happens to be running on the machine.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit


def test_liveness_reports_ok_without_dependencies(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"] == "0.1.0"


def test_readiness_fails_when_database_is_unreachable(
    client: TestClient, db_unreachable: None
) -> None:
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "unavailable"
    assert body["checks"]["database"]["status"] == "unavailable"
    assert body["checks"]["database"]["detail"]


def test_readiness_passes_when_required_dependencies_answer(
    client: TestClient, db_reachable: None
) -> None:
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["checks"]["database"]["status"] == "ok"


def test_readiness_marks_unused_backends_as_disabled(
    client: TestClient, db_reachable: None
) -> None:
    body = client.get("/api/v1/health/ready").json()
    assert body["checks"]["redis"]["status"] == "disabled"
    assert body["checks"]["vector_store"]["status"] == "disabled"


def test_readiness_in_demo_mode_expects_pgvector(
    demo_client: TestClient, db_unreachable: None
) -> None:
    body = demo_client.get("/api/v1/health/ready").json()
    assert body["checks"]["vector_store"]["status"] == "unavailable"
    assert "pgvector" in (body["checks"]["vector_store"]["detail"] or "")
    assert body["checks"]["redis"]["status"] == "disabled"


def test_readiness_in_demo_mode_passes_with_postgres(
    demo_client: TestClient, db_reachable: None
) -> None:
    response = demo_client.get("/api/v1/health/ready")
    assert response.status_code == 200
    checks = response.json()["checks"]
    assert checks["vector_store"]["status"] == "ok"
    assert checks["graph_store"]["status"] == "ok"
