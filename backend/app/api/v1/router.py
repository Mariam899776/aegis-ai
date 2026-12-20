"""Version 1 API surface.

Only the endpoints implemented so far are mounted. docs/API.md lists the full
planned contract and marks which milestone delivers each group.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import (
    agent,
    audit,
    auth,
    chat,
    documents,
    graph,
    health,
    ingestion,
    organizations,
    profiles,
    retrieval,
    risks,
    roles,
    system,
    users,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(system.router)
api_router.include_router(auth.router)
api_router.include_router(organizations.router)
api_router.include_router(users.router)
api_router.include_router(roles.router)
api_router.include_router(documents.router)
api_router.include_router(ingestion.router)
api_router.include_router(retrieval.router)
api_router.include_router(chat.router)
api_router.include_router(graph.router)
api_router.include_router(agent.router)
api_router.include_router(risks.router)
api_router.include_router(profiles.router)
api_router.include_router(audit.router)
