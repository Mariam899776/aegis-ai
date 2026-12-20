"""AEGIS AI API entrypoint.

``create_app`` is a factory so tests can build an application with overridden
settings without mutating global state.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import RequestContextMiddleware
from app.db.session import dispose_engine, get_session_factory
from app.services.agent.runner import DatabaseContext
from app.services.agent.state import AgentConfig
from app.services.ingestion.recovery import mark_interrupted
from app.services.ingestion.runner import InlineRunner, ThreadedRunner
from app.services.ingestion.storage import DocumentStorage

logger = get_logger(__name__)

API_DESCRIPTION = """
Enterprise intelligence and risk analysis over large document collections.

Every factual answer returned by this API carries citations that resolve to a
retrieved chunk: document id, filename, page, section and the exact passage. If
the retrieved evidence does not support a claim, the API abstains instead of
answering.

Endpoints are added milestone by milestone; `GET /api/v1/system/info` reports
which capabilities the current deployment actually provides.
""".strip()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    logger.info(
        "application_starting",
        version=settings.app_version,
        environment=settings.environment.value,
        deployment_mode=settings.deployment_mode.value,
    )
    # A document left mid-ingestion by a stopped process is marked failed here, so a
    # restart reports it instead of polling a stage nothing is working on.
    try:
        mark_interrupted(settings)
    except Exception:  # pragma: no cover - a repair must never stop the application
        logger.exception("interrupted_ingestion_sweep_failed")
    yield
    runner = getattr(app.state, "runner", None)
    if runner is not None:
        runner.shutdown()
    dispose_engine()
    logger.info("application_stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=API_DESCRIPTION,
        docs_url="/docs" if not settings.is_production else "/docs",
        redoc_url=None,
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.session_factory = get_session_factory(settings)
    app.state.storage = DocumentStorage(settings.storage_root)
    # The agent's impure steps are built per run from the settings, and the factory is
    # on the application state so a test can substitute a context with no database
    # behind it - the same seam the session dependency already gives the tests.
    app.state.agent_context_factory = lambda active: DatabaseContext(
        active, AgentConfig.from_settings(active)
    )
    app.state.runner = (
        InlineRunner(settings, app.state.storage)
        if settings.ingestion_inline
        else ThreadedRunner(settings, app.state.storage)
    )

    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)

    @app.get("/", include_in_schema=False)
    def root() -> JSONResponse:
        return JSONResponse(
            {
                "name": settings.app_name,
                "version": settings.app_version,
                "docs": "/docs",
                "api": settings.api_v1_prefix,
            }
        )

    return app


app = create_app()
