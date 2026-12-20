"""Shared FastAPI dependencies."""

from __future__ import annotations

from fastapi import Request

from app.core.config import Settings


def get_app_settings(request: Request) -> Settings:
    """Settings bound to the running application.

    Endpoints must use this rather than the process-wide ``get_settings()`` so
    that a test, a worker or a second app instance can run with its own
    configuration without mutating global state.
    """
    return request.app.state.settings
