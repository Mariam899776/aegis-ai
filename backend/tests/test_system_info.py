"""The capability endpoint must describe the deployment truthfully."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit


def test_full_mode_reports_qdrant_and_neo4j(client: TestClient) -> None:
    body = client.get("/api/v1/system/info").json()
    assert body["deployment_mode"] == "full"
    assert body["backends"]["vector"] == "qdrant"
    assert body["backends"]["graph"] == "neo4j"
    assert body["features"]["neo4j_graph"] is True
    assert body["features"]["background_workers"] is True


def test_demo_mode_reports_degraded_backends(demo_client: TestClient) -> None:
    body = demo_client.get("/api/v1/system/info").json()
    assert body["deployment_mode"] == "demo"
    assert body["backends"]["vector"] == "pgvector"
    assert body["backends"]["graph"] == "relational"
    assert body["features"]["neo4j_graph"] is False
    assert body["features"]["cross_encoder_reranking"] is False


def test_database_credentials_are_never_exposed(client: TestClient) -> None:
    raw = client.get("/api/v1/system/info").text
    assert "aegis:aegis@" not in raw
    assert "password" not in raw.lower()
