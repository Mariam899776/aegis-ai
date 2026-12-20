"""Readiness against a real PostgreSQL server.

Skipped unless AEGIS_TEST_DB_URL is set, so the suite passes on a machine with
no database while still covering the real probe in CI.
"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

pytestmark = pytest.mark.integration

TEST_DB_URL = os.environ.get("AEGIS_TEST_DB_URL") or os.environ.get("AEGIS_DB_URL")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not TEST_DB_URL, reason="set AEGIS_TEST_DB_URL to run integration tests"),
]


def test_readiness_reports_a_live_database() -> None:
    settings = Settings(db={"url": TEST_DB_URL})  # type: ignore[arg-type]
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json()["checks"]["database"]["status"] == "ok"
