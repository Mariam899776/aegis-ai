"""The published contract must build, and implemented routes must be documented."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit


def test_openapi_schema_builds(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert schema["info"]["title"] == "AEGIS AI"
    for path in ("/api/v1/health/live", "/api/v1/health/ready", "/api/v1/system/info"):
        assert path in schema["paths"]


def test_docs_page_is_served(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
