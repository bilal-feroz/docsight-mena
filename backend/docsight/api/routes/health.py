"""Liveness and readiness.

Two separate endpoints because they answer different questions. ``/health`` is
"is this process alive?" and must stay cheap and dependency-free — a liveness
probe that touches the database will restart a healthy API when the database
blips. ``/ready`` is "can this process serve traffic?" and does check
dependencies.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text

from docsight.api.deps import AppResources, get_resources
from docsight.logging import get_logger
from docsight.schemas.api import HealthResponse, ReadinessResponse

logger = get_logger(__name__)
router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness")
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/ready", response_model=ReadinessResponse, summary="Readiness")
def ready(
    resources: Annotated[AppResources, Depends(get_resources)],
    response: Response,
) -> ReadinessResponse:
    """Report whether dependencies are usable.

    Deliberately exposes no version or dependency detail beyond booleans — a
    readiness endpoint is often the most reachable thing on a service.
    """
    database_ok = True
    try:
        with resources.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        logger.exception("readiness_database_check_failed")
        database_ok = False

    provider_ready = getattr(resources.provider, "name", None) is not None

    ok = database_ok and provider_ready
    if not ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="ready" if ok else "not_ready",
        database=database_ok,
        ocr_provider_ready=provider_ready,
    )
