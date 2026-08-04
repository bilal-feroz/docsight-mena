"""FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response
from ulid import ULID

from docsight.api.context import REQUEST_ID_HEADER, set_request_id
from docsight.api.deps import AppResources
from docsight.api.errors import register_error_handlers
from docsight.api.routes import documents, health, review
from docsight.config import Settings, get_settings
from docsight.db import create_all, create_db_engine, create_session_factory
from docsight.ingest import DocumentStorage
from docsight.logging import configure_logging, get_logger
from docsight.ocr import build_provider

logger = get_logger(__name__)

API_PREFIX = "/api/v1"


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Assign a request id and log the outcome of every request.

    The id is echoed in a response header and stamped on every log line and
    error body for the request, so a user reporting a failure can quote one
    value that leads straight to the relevant logs.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get(REQUEST_ID_HEADER)
        # An inbound id is accepted for tracing across a gateway but is length
        # capped, since it is echoed back and written to logs.
        request_id = (incoming or str(ULID()))[:64]
        set_request_id(request_id)

        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        logger.info(
            "request_complete",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            request_id=request_id,
        )
        return response


def build_resources(settings: Settings) -> AppResources:
    engine = create_db_engine(settings.database_url)
    create_all(engine)

    storage = DocumentStorage(settings.storage_root_resolved)
    storage.ensure_ready()

    provider = build_provider(settings, ground_truth_dir=settings.oracle_ground_truth_dir)

    return AppResources(
        settings=settings,
        engine=engine,
        session_factory=create_session_factory(engine),
        storage=storage,
        provider=provider,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or get_settings()
    configure_logging(level=resolved.log_level, json_output=resolved.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.resources = build_resources(resolved)
        logger.info(
            "api_started",
            env=resolved.env,
            ocr_provider=resolved.ocr_provider,
        )
        try:
            yield
        finally:
            app.state.resources.engine.dispose()
            logger.info("api_stopped")

    app = FastAPI(
        title="DocSight MENA",
        description=(
            "Arabic-English document intelligence for invoices. "
            "Extraction is asynchronous: upload returns 202 and the result is "
            "polled, because OCR costs seconds to tens of seconds per page."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        # Never "*": the browser would then be permitted to read responses from
        # any origin the user happens to visit.
        allow_origins=resolved.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Content-Type", REQUEST_ID_HEADER],
    )

    register_error_handlers(app)

    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(documents.router, prefix=API_PREFIX)
    app.include_router(review.router, prefix=API_PREFIX)

    return app
