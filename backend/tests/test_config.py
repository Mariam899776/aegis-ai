"""Configuration guards: fail fast, never ship a default secret."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import DeploymentMode, Environment, Settings

pytestmark = pytest.mark.unit


def test_production_requires_a_jwt_secret() -> None:
    settings = Settings(environment=Environment.PRODUCTION)
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        settings.validate_runtime()


def test_production_rejects_debug_mode() -> None:
    settings = Settings(environment=Environment.PRODUCTION, debug=True)
    with pytest.raises(RuntimeError, match="DEBUG"):
        settings.validate_runtime()


def test_development_tolerates_missing_secret() -> None:
    Settings(environment=Environment.DEVELOPMENT).validate_runtime()


def test_cors_origins_accept_a_comma_separated_string(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AEGIS_CORS_ORIGINS", "https://app.example.com, https://aegis.example.com")
    settings = Settings()
    assert settings.cors_origins == ["https://app.example.com", "https://aegis.example.com"]


def test_demo_mode_selects_pgvector_and_relational_graph() -> None:
    settings = Settings(deployment_mode=DeploymentMode.DEMO)
    assert settings.vector_backend.value == "pgvector"
    assert settings.graph_backend.value == "relational"


def test_database_url_password_is_masked() -> None:
    settings = Settings(db={"url": "postgresql+psycopg://user:s3cret@db:5432/aegis"})  # type: ignore[arg-type]
    assert "s3cret" not in settings.db.safe_url
    assert "user" in settings.db.safe_url


def test_non_postgres_url_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(db={"url": "sqlite:///./local.db"})  # type: ignore[arg-type]
