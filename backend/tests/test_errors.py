"""Error envelope, request correlation and security headers."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import Environment
from app.core.errors import NotFoundError
from app.main import create_app
from tests.conftest import make_settings

pytestmark = pytest.mark.unit


def test_unknown_route_returns_error_envelope(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["request_id"]
    assert response.headers["X-Request-ID"] == error["request_id"]


def test_client_supplied_request_id_is_echoed(client: TestClient) -> None:
    response = client.get("/api/v1/health/live", headers={"X-Request-ID": "req_abc123"})
    assert response.headers["X-Request-ID"] == "req_abc123"


def test_validation_error_lists_the_offending_field(settings) -> None:
    app = create_app(settings)

    @app.get("/api/v1/_test/validated")
    def _validated(limit: int) -> dict[str, int]:
        return {"limit": limit}

    with TestClient(app) as client:
        response = client.get("/api/v1/_test/validated", params={"limit": "not-a-number"})

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["field"] == "query.limit"


def test_application_error_maps_to_its_status(settings) -> None:
    app = create_app(settings)

    @app.get("/api/v1/_test/boom")
    def _boom() -> None:
        raise NotFoundError("No such project.")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/_test/boom")

    assert response.status_code == 404
    assert response.json()["error"]["message"] == "No such project."


def test_security_headers_are_present(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"


def test_internal_error_detail_is_not_leaked() -> None:
    app = create_app(make_settings(environment=Environment.PRODUCTION, log_json=False))

    @app.get("/api/v1/_test/crash")
    def _crash() -> None:
        raise RuntimeError("database password is hunter2")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/_test/crash")

    assert response.status_code == 500
    assert "hunter2" not in response.text
    assert response.json()["error"]["code"] == "internal_error"
