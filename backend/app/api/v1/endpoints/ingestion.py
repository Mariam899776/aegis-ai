"""Processing queue: what ran, what failed, and why.

The processing monitor reads these endpoints. A failed job carries a stable error
code and a message the user can act on, which is the difference between a
document that failed and a document that vanished into "processing".
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_permissions
from app.core.errors import NotFoundError
from app.db.models import IngestionJob
from app.db.models.enums import IngestionStatus
from app.schemas.common import Page, PageMeta
from app.schemas.documents import IngestionJobOut
from app.services.ingestion.pipeline import IngestionService
from app.services.tenancy.service import Principal

router = APIRouter(prefix="/ingestion", tags=["ingestion"])


def get_ingestion(request: Request, session: Session = Depends(get_session)) -> IngestionService:
    return IngestionService(session, request.app.state.settings, request.app.state.storage)


@router.get("/jobs", response_model=Page[IngestionJobOut], summary="Processing jobs")
def list_jobs(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_filter: IngestionStatus | None = Query(default=None, alias="status"),
    principal: Principal = Depends(require_permissions("documents:read")),
    session: Session = Depends(get_session),
) -> Page[IngestionJobOut]:
    base = select(IngestionJob).where(IngestionJob.organization_id == principal.organization_id)
    if status_filter is not None:
        base = base.where(IngestionJob.status == status_filter)
    total = int(session.execute(select(func.count()).select_from(base.subquery())).scalar_one())
    rows = list(
        session.execute(
            base.order_by(IngestionJob.created_at.desc()).limit(limit).offset(offset)
        ).scalars()
    )
    return Page[IngestionJobOut](
        items=[IngestionJobOut.model_validate(row) for row in rows],
        meta=PageMeta(total=total, limit=limit, offset=offset, has_more=offset + len(rows) < total),
    )


@router.get("/jobs/{job_id}", response_model=IngestionJobOut, summary="One job")
def get_job(
    job_id: uuid.UUID,
    principal: Principal = Depends(require_permissions("documents:read")),
    session: Session = Depends(get_session),
) -> IngestionJobOut:
    job = session.get(IngestionJob, job_id)
    if job is None or job.organization_id != principal.organization_id:
        raise NotFoundError("Job not found.")
    return IngestionJobOut.model_validate(job)


@router.post(
    "/jobs/{job_id}/retry",
    response_model=IngestionJobOut,
    status_code=202,
    summary="Retry a failed job",
)
def retry_job(
    job_id: uuid.UUID,
    request: Request,
    principal: Principal = Depends(require_permissions("documents:write")),
    ingestion: IngestionService = Depends(get_ingestion),
) -> IngestionJobOut:
    job = ingestion.retry(principal, job_id)
    request.app.state.runner.enqueue(job.id, session=ingestion.session)
    return IngestionJobOut.model_validate(job)
