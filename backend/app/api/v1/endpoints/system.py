"""Deployment self-description.

The frontend reads this at boot to decide which capabilities to show. A feature
that the current deployment cannot serve is reported as ``false`` so the UI can
label it, instead of rendering a control that would fail when used.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_app_settings
from app.core.config import DeploymentMode, Settings
from app.schemas.common import SystemInfoResponse

router = APIRouter(tags=["system"])


@router.get("/system/info", response_model=SystemInfoResponse, summary="Deployment capabilities")
def system_info(settings: Settings = Depends(get_app_settings)) -> SystemInfoResponse:
    demo = settings.deployment_mode is DeploymentMode.DEMO
    return SystemInfoResponse(
        name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment.value,
        deployment_mode=settings.deployment_mode.value,
        features={
            "dense_retrieval": True,
            "sparse_retrieval_bm25": True,
            "cross_encoder_reranking": not demo,
            "knowledge_graph": True,
            "neo4j_graph": not demo,
            "agentic_workflow": True,
            "background_workers": not demo,
            "streaming_chat": True,
        },
        backends={
            "relational": "postgresql",
            "vector": settings.vector_backend.value,
            "graph": settings.graph_backend.value,
            "cache": "redis" if not demo and settings.redis.enabled else "none",
        },
        models={
            "embedding": settings.embedding_model,
            "reranker": settings.reranker_model,
        },
        api_prefix=settings.api_v1_prefix,
        docs_url="/docs",
    )
