"""Liveness and readiness.

``/health/live`` answers whether the process is running. It never touches a
dependency, so an orchestrator does not restart a healthy process because a
database is briefly down.

``/health/ready`` answers whether the API can serve traffic, and reports each
dependency separately. It returns 503 when a dependency the deployment mode
actually relies on is unavailable. A backend that this mode does not use at all
(such as Neo4j in demo mode) is reported as ``disabled`` rather than healthy,
so the response never overstates what is running.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.deps import get_app_settings
from app.core.config import DeploymentMode, Settings
from app.db.session import check_database
from app.schemas.common import HealthCheck, LivenessResponse, ReadinessResponse

router = APIRouter(tags=["health"])


@router.get("/health/live", response_model=LivenessResponse, summary="Process liveness")
def liveness(settings: Settings = Depends(get_app_settings)) -> LivenessResponse:
    return LivenessResponse(status="ok", version=settings.app_version)


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    summary="Dependency readiness",
    responses={
        503: {
            "model": ReadinessResponse,
            "description": "A required dependency is unavailable",
        }
    },
)
def readiness(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
) -> ReadinessResponse:
    checks: dict[str, HealthCheck] = {}

    db_ok, db_error = check_database(settings)
    checks["database"] = HealthCheck(
        status="ok" if db_ok else "unavailable",
        detail=None if db_ok else f"connection failed ({db_error})",
    )

    if settings.deployment_mode is DeploymentMode.DEMO:
        checks["vector_store"] = HealthCheck(
            status="ok" if db_ok else "unavailable",
            detail="pgvector inside PostgreSQL"
            if db_ok
            else "pgvector inside PostgreSQL (unavailable: database unreachable)",
        )
        checks["graph_store"] = HealthCheck(
            status="ok" if db_ok else "unavailable",
            detail="relational graph tables, Neo4j not used in demo mode"
            if db_ok
            else "relational graph tables (unavailable: database unreachable)",
        )
        checks["redis"] = HealthCheck(
            status="disabled", detail="demo mode uses in-process task execution"
        )
    else:
        # Wired up in Milestone 2 (Redis) and Milestone 7 (Neo4j). Until then the
        # endpoint says so instead of pretending the check ran.
        checks["redis"] = HealthCheck(
            status="disabled", detail="health probe arrives with Milestone 2"
        )
        checks["vector_store"] = HealthCheck(
            status="disabled", detail="Qdrant probe arrives with Milestone 4"
        )
        checks["graph_store"] = HealthCheck(
            status="disabled", detail="Neo4j probe arrives with Milestone 7"
        )

    required = {"database"}
    if settings.deployment_mode is DeploymentMode.DEMO:
        required |= {"vector_store", "graph_store"}

    healthy = all(checks[name].status == "ok" for name in required)
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="ok" if healthy else "unavailable",
        checks=checks,
        request_id=getattr(request.state, "request_id", None),
    )
