"""Test fixtures.

Unit tests build the application with an explicit settings object so they never
depend on a developer's .env file.

Database tests need a real PostgreSQL. They are skipped unless ``AEGIS_TEST_DB_URL``
is set, which CI provides and which ``python scripts/local_pg.py`` produces
locally. Each test runs inside a transaction that is rolled back afterwards, so
tests cannot see each other's rows and the schema is migrated only once per run.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from alembic import command
from alembic.config import Config
from app.api.v1.endpoints import health as health_endpoint
from app.core.config import (
    DeploymentMode,
    Environment,
    Settings,
    VectorBackend,
    reset_settings_cache,
)
from app.core.rate_limit import InMemoryRateLimiter, set_rate_limiter
from app.main import create_app

TEST_DB_URL = os.environ.get("AEGIS_TEST_DB_URL")

requires_db = pytest.mark.skipif(
    not TEST_DB_URL, reason="set AEGIS_TEST_DB_URL (see scripts/local_pg.py) to run database tests"
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep the developer's shell environment out of the test run."""
    for key in list(os.environ):
        if key.startswith("AEGIS_"):
            monkeypatch.delenv(key, raising=False)
    reset_settings_cache()
    yield
    reset_settings_cache()


@pytest.fixture(autouse=True)
def _fresh_rate_limiter() -> Iterator[None]:
    set_rate_limiter(InMemoryRateLimiter())
    yield
    set_rate_limiter(None)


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


# ---------------------------------------------------------------- database
@pytest.fixture(scope="session")
def migrated_engine() -> Iterator[Engine]:
    """Migrate the test database once per session with the real Alembic chain."""
    assert TEST_DB_URL is not None
    engine = create_engine(TEST_DB_URL)
    config = Config(str(_backend_dir() / "alembic.ini"))
    config.set_main_option("script_location", str(_backend_dir() / "alembic"))
    config.set_main_option("sqlalchemy.url", TEST_DB_URL)
    os.environ.setdefault("AEGIS_DB_URL", TEST_DB_URL)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    yield engine
    engine.dispose()


def _backend_dir():
    from pathlib import Path

    return Path(__file__).resolve().parents[1]


@pytest.fixture
def db(migrated_engine: Engine) -> Iterator[Session]:
    """A session whose work is rolled back when the test ends.

    The outer transaction is never committed, so the schema stays empty between
    tests without truncating tables.
    """
    connection = migrated_engine.connect()
    transaction = connection.begin()
    # autoflush is off to match the application's session factory. With it on, a
    # pending row is flushed before the next SELECT, which hides real duplicate-key
    # failures: the suite passed while production rejected the document.
    session = Session(
        bind=connection,
        autoflush=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def db_settings(tmp_path) -> Settings:
    """Settings for a database test: real Postgres, temporary storage, inline jobs."""
    return make_settings(
        db={"url": TEST_DB_URL},  # type: ignore[arg-type]
        storage_root=str(tmp_path / "storage"),
        ingestion_inline=True,
        vector_backend_override=VectorBackend.PGVECTOR,
    )


@pytest.fixture
def storage_root(db_settings: Settings):
    from pathlib import Path

    return Path(db_settings.storage_root)


@pytest.fixture
def api(db: Session, db_settings: Settings) -> Iterator[TestClient]:
    """Test client whose request sessions share the test's transaction."""
    from app.api.deps import get_session

    app = create_app(db_settings)
    app.dependency_overrides[get_session] = lambda: db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


# ---------------------------------------------------------------- helpers
@pytest.fixture
def register_org(api: TestClient):
    """Create an organization and return (tokens, headers, payload)."""

    def _register(
        *,
        organization_name: str = "Northwind Industrial Group",
        email: str | None = None,
        password: str = "correct-horse-battery-9",
        full_name: str = "Mariam Shebl",
    ) -> dict:
        unique = uuid.uuid4().hex[:8]
        response = api.post(
            "/api/v1/auth/register",
            json={
                "organization_name": f"{organization_name} {unique}",
                "full_name": full_name,
                "email": email or f"owner-{unique}@example.com",
                "password": password,
            },
        )
        assert response.status_code == 201, response.text
        body = response.json()
        return {
            "body": body,
            "email": email or body["user"]["email"],
            "password": password,
            "headers": {"Authorization": f"Bearer {body['access_token']}"},
            "refresh": body["refresh_token"],
        }

    return _register


@pytest.fixture
def add_member(api: TestClient):
    """Create a member with a given role and sign them in.

    Returns the member's headers, ids and password so a test can act as them.
    """

    def _add(
        owner_headers: dict[str, str],
        *,
        role: str,
        email: str | None = None,
        password: str = "member-passphrase-2026",
        full_name: str = "Team Member",
    ) -> dict:
        roles = api.get("/api/v1/roles", headers=owner_headers).json()
        role_id = next(item["id"] for item in roles if item["name"] == role)
        unique = uuid.uuid4().hex[:8]
        address = email or f"{role}-{unique}@example.com"

        created = api.post(
            "/api/v1/users",
            headers=owner_headers,
            json={
                "email": address,
                "full_name": full_name,
                "password": password,
                "role_id": role_id,
            },
        )
        assert created.status_code == 201, created.text
        membership = created.json()

        login = api.post("/api/v1/auth/login", json={"email": address, "password": password})
        assert login.status_code == 200, login.text
        tokens = login.json()
        return {
            "membership": membership,
            "email": address,
            "password": password,
            "role_id": role_id,
            "headers": bearer(tokens["access_token"]),
            "refresh": tokens["refresh_token"],
            "permissions": tokens["permissions"],
        }

    return _add


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def truncate_all(engine: Engine) -> None:
    """Empty every table (used only by tests that must bypass the transaction)."""
    with engine.begin() as connection:
        tables = (
            connection.execute(
                text(
                    "SELECT tablename FROM pg_tables WHERE schemaname='public' "
                    "AND tablename <> 'alembic_version'"
                )
            )
            .scalars()
            .all()
        )
        if tables:
            connection.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
