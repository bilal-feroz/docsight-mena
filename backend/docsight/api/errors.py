"""Uniform error handling.

Every failure leaves the API in the same shape: a stable machine-readable
``code``, a message safe to show a user, and the request id. Stack traces,
filesystem paths, client filenames and document content never reach the client —
they go to the logs, keyed by the same request id so an operator can join the
two.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from docsight.api.context import current_request_id
from docsight.ingest import StoragePathError, UploadRejectedError
from docsight.logging import get_logger
from docsight.ocr.base import OcrError
from docsight.schemas.api import ErrorDetail, ErrorResponse

logger = get_logger(__name__)

# Upload rejection reasons that are the client's fault in a specific way.
_STATUS_BY_CODE: dict[str, int] = {
    "unsupported_media_type": status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
    "content_mismatch": status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
    "unrecognised_content": status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
    "file_too_large": status.HTTP_413_CONTENT_TOO_LARGE,
    "too_many_pages": status.HTTP_413_CONTENT_TOO_LARGE,
    "empty_file": status.HTTP_400_BAD_REQUEST,
    "unreadable_pdf": status.HTTP_400_BAD_REQUEST,
    "unreadable_image": status.HTTP_400_BAD_REQUEST,
    "empty_pdf": status.HTTP_400_BAD_REQUEST,
}


def error_response(code: str, message: str, status_code: int) -> JSONResponse:
    body = ErrorResponse(
        error=ErrorDetail(code=code, message=message, request_id=current_request_id())
    )
    return JSONResponse(status_code=status_code, content=body.model_dump())


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(UploadRejectedError)
    async def _upload_rejected(_request: Request, exc: UploadRejectedError) -> JSONResponse:
        status_code = _STATUS_BY_CODE.get(exc.code, status.HTTP_400_BAD_REQUEST)
        logger.info("upload_rejected", error_code=exc.code)
        return error_response(exc.code, exc.message, status_code)

    @app.exception_handler(StoragePathError)
    async def _storage_path(_request: Request, exc: StoragePathError) -> JSONResponse:
        # The offending path is logged, never returned: echoing it back would
        # confirm the shape of the filesystem to whoever probed it.
        logger.warning("storage_path_rejected", detail=str(exc))
        return error_response(
            "invalid_document_id",
            "The document identifier is not valid.",
            status.HTTP_400_BAD_REQUEST,
        )

    @app.exception_handler(OcrError)
    async def _ocr_error(_request: Request, exc: OcrError) -> JSONResponse:
        logger.error("ocr_error", provider=exc.provider)
        return error_response(
            "ocr_failed",
            "Text recognition failed for this document.",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # Pydantic's raw errors can quote submitted values; only the field
        # locations are surfaced.
        fields = [".".join(str(part) for part in error["loc"][1:]) for error in exc.errors()]
        message = "Invalid request."
        if fields:
            message = f"Invalid request. Check: {', '.join(sorted(set(fields))[:5])}."
        return error_response("validation_error", message, status.HTTP_422_UNPROCESSABLE_CONTENT)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {
            status.HTTP_404_NOT_FOUND: "not_found",
            status.HTTP_405_METHOD_NOT_ALLOWED: "method_not_allowed",
            status.HTTP_409_CONFLICT: "conflict",
        }.get(exc.status_code, "http_error")
        detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return error_response(code, detail, exc.status_code)

    @app.exception_handler(Exception)
    async def _unhandled(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_error", error_type=type(exc).__name__)
        return error_response(
            "internal_error",
            "An unexpected error occurred.",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


ExceptionHandler = Callable[[Request, Exception], Awaitable[JSONResponse]]
