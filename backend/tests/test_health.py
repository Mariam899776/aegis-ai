"""Health and readiness contracts.

``/health/live`` must not depend on anything external. ``/health/ready`` must
return 503 when PostgreSQL is unreachable, which is the case in this unit-test
environment, and it must never report a dependency as healthy without probing
it.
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


def test_readiness_fails_when_database_is_unreachable(client: TestClient) -> None:
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "unavailable"
    assert body["checks"]["database"]["status"] == "unavailable"
    assert body["checks"]["database"]["detail"]


def test_readiness_marks_unused_backends_as_disabled(client: TestClient) -> None:
    body = client.get("/api/v1/health/ready").json()
    assert body["checks"]["redis"]["status"] == "disabled"


def test_readiness_in_demo_mode_expects_pgvector(demo_client: TestClient) -> None:
    body = demo_client.get("/api/v1/health/ready").json()
    assert body["checks"]["vector_store"]["status"] == "unavailable"
    assert "pgvector" in (body["checks"]["vector_store"]["detail"] or "")
    assert body["checks"]["redis"]["status"] == "disabled"
