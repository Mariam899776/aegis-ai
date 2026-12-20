"""Version 1 API surface.

Only the endpoints implemented so far are mounted. The remaining groups from the
specification are added milestone by milestone; docs/API.md lists the full
planned contract and marks which milestone delivers each group.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import health, system

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(system.router)
