"""Test fixtures.

Unit tests build the application with an explicit settings object so they never
depend on a developer's .env file. Integration tests that need PostgreSQL are
marked ``integration`` and are skipped when AEGIS_TEST_DB_URL is unset.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.api.v1.endpoints import health as health_endpoint
from app.core.config import DeploymentMode, Environment, Settings, reset_settings_cache
from app.main import create_app


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep the developer's shell environment out of the test run."""
    for key in list(os.environ):
        if key.startswith("AEGIS_"):
            monkeypatch.delenv(key, raising=False)
    reset_settings_cache()
    yield
    reset_settings_cache()


def make_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "environment": Environment.TEST,
        "deployment_mode": DeploymentMode.FULL,
        "log_json": False,
        "log_level": "WARNING",
    }
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def demo_client() -> Iterator[TestClient]:
    app = create_app(make_settings(deployment_mode=DeploymentMode.DEMO))
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def db_unreachable(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the readiness probe report PostgreSQL as down.

    Patched rather than relying on the absence of a database, so the test means
    the same thing on a laptop and in CI where PostgreSQL is running.
    """
    monkeypatch.setattr(
        health_endpoint, "check_database", lambda settings=None: (False, "OperationalError")
    )


@pytest.fixture
def db_reachable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health_endpoint, "check_database", lambda settings=None: (True, None))
