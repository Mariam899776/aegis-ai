"""Shared response models."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class ErrorDetail(BaseModel):
    field: str | None = None
    reason: str | None = None


class ErrorBody(BaseModel):
    code: str = Field(description="Stable machine-readable error code.")
    message: str = Field(description="Human-readable explanation, safe to display.")
    details: list[ErrorDetail] = Field(default_factory=list)
    request_id: str = Field(description="Correlates this error with the server log line.")


class ErrorResponse(BaseModel):
    error: ErrorBody


class PageMeta(BaseModel):
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)
    has_more: bool


class Page(BaseModel, Generic[T]):
    items: list[T]
    meta: PageMeta


class MessageResponse(BaseModel):
    message: str


class HealthCheck(BaseModel):
    status: str = Field(description="One of: ok, degraded, unavailable, disabled.")
    detail: str | None = None


class LivenessResponse(BaseModel):
    status: str
    version: str


class ReadinessResponse(BaseModel):
    status: str
    checks: dict[str, HealthCheck]
    request_id: str | None = None


class SystemInfoResponse(BaseModel):
    name: str
    version: str
    environment: str
    deployment_mode: str
    features: dict[str, bool]
    backends: dict[str, str]
    models: dict[str, Any]
    api_prefix: str
    docs_url: str | None = None
