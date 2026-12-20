"""Database engine and session management.

The engine is created lazily so that importing the application (for OpenAPI
generation, CLI tooling, or unit tests that do not touch the database) does not
require a reachable PostgreSQL server.
"""

from __future__ import annotations

from collections.abc import Generator, Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# Engines and factories are cached per database URL rather than globally: the
# API, a background worker and a test can each run with their own settings, and a
# worker must never inherit a factory built from a different configuration.
_engines: dict[str, Engine] = {}
_factories: dict[str, sessionmaker[Session]] = {}


def get_engine(settings: Settings | None = None) -> Engine:
    settings = settings or get_settings()
    engine = _engines.get(settings.db.url)
    if engine is None:
        engine = create_engine(
            settings.db.url,
            pool_pre_ping=True,
            pool_size=settings.db.pool_size,
            max_overflow=settings.db.max_overflow,
            pool_timeout=settings.db.pool_timeout_seconds,
            pool_recycle=settings.db.pool_recycle_seconds,
            echo=settings.db.echo,
            connect_args={"connect_timeout": 5},
        )
        _engines[settings.db.url] = engine
    return engine


def get_session_factory(settings: Settings | None = None) -> sessionmaker[Session]:
    settings = settings or get_settings()
    factory = _factories.get(settings.db.url)
    if factory is None:
        factory = sessionmaker(
            bind=get_engine(settings), autoflush=False, autocommit=False, expire_on_commit=False
        )
        _factories[settings.db.url] = factory
    return factory


def dispose_engine() -> None:
    """Release pooled connections (used on shutdown and in tests)."""
    for engine in _engines.values():
        engine.dispose()
    _engines.clear()
    _factories.clear()


@contextmanager
def session_scope(settings: Settings | None = None) -> Iterator[Session]:
    """Transactional scope for background work and scripts.

    Takes the settings explicitly so a worker uses the same configuration as the
    application that queued the job, rather than whatever the process environment
    happens to hold.
    """
    session = get_session_factory(settings)()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db(settings: Settings | None = None) -> Generator[Session, None, None]:
    """FastAPI dependency yielding a request-scoped session.

    The session is rolled back when the request fails so a partially applied
    write never survives an exception.
    """
    session = get_session_factory(settings)()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_database(settings: Settings | None = None) -> tuple[bool, str | None]:
    """Run a trivial query. Returns ``(healthy, error_message)``."""
    try:
        engine = get_engine(settings)
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True, None
    except Exception as exc:  # pragma: no cover - depends on external service
        logger.warning("database_check_failed", error=str(exc))
        return False, exc.__class__.__name__
