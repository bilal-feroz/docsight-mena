"""Document upload, status, page images and export."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse

from docsight.api.corrections import export_payload
from docsight.api.deps import get_repository, get_settings_dep, get_storage
from docsight.config import Settings
from docsight.db import DocumentRepository
from docsight.db.models import Document
from docsight.ingest import (
    DocumentStorage,
    new_document_id,
    page_count_of,
    validate_upload,
)
from docsight.ingest.validation import UploadRejectedError
from docsight.logging import get_logger
from docsight.schemas.api import (
    DocumentResponse,
    DocumentSummary,
    ErrorDetail,
    UploadAccepted,
)
from docsight.schemas.enums import DocumentStatus, ReviewStatus
from docsight.schemas.invoice import InvoiceDocument

logger = get_logger(__name__)
router = APIRouter(tags=["documents"])

_UPLOAD_CHUNK = 64 * 1024


def _chunks(upload: UploadFile) -> Iterator[bytes]:
    """Yield the upload in fixed-size chunks.

    Streaming rather than calling ``.read()`` is what lets the size limit abort
    before the whole payload is resident.
    """
    while True:
        chunk = upload.file.read(_UPLOAD_CHUNK)
        if not chunk:
            return
        yield chunk


def _to_response(document: Document) -> DocumentResponse:
    result: InvoiceDocument | None = None
    if document.extraction is not None:
        result = InvoiceDocument.model_validate(document.extraction.payload)

    error: ErrorDetail | None = None
    if document.error_code is not None:
        from docsight.api.context import current_request_id

        error = ErrorDetail(
            code=document.error_code,
            message=document.error_message or "Processing failed.",
            request_id=current_request_id(),
        )

    return DocumentResponse(
        document_id=document.id,
        status=DocumentStatus(document.status),
        review_status=ReviewStatus(document.review_status),
        original_filename=document.original_filename,
        media_type=document.media_type,
        size_bytes=document.size_bytes,
        page_count=document.page_count,
        timings_ms=dict(document.timings or {}),
        error=error,
        created_at=document.created_at,
        updated_at=document.updated_at,
        result=result,
    )


def _require(repository: DocumentRepository, document_id: str) -> Document:
    document = repository.get(document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    return document


@router.post(
    "/documents",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=UploadAccepted,
    summary="Upload a document for processing",
)
def upload_document(
    settings: Annotated[Settings, Depends(get_settings_dep)],
    storage: Annotated[DocumentStorage, Depends(get_storage)],
    repository: Annotated[DocumentRepository, Depends(get_repository)],
    file: Annotated[UploadFile, File()],
) -> UploadAccepted:
    """Validate and queue a document.

    Returns ``202`` immediately. Extraction is asynchronous because OCR costs
    tens of seconds per page and no reasonable HTTP timeout accommodates it
    (ADR-0004).
    """
    validated = validate_upload(
        _chunks(file),
        filename=file.filename or "upload",
        max_bytes=settings.max_upload_bytes,
    )

    # Reject a page-count bomb here rather than letting the worker discover it,
    # so the client learns immediately instead of after a queue wait.
    pages = page_count_of(validated)
    if pages > settings.max_pdf_pages:
        raise UploadRejectedError(
            "too_many_pages",
            f"The document has {pages} pages; the maximum is {settings.max_pdf_pages}.",
        )

    document_id = new_document_id()
    storage.save_original(document_id, validated)
    document = repository.create(
        document_id=document_id,
        original_filename=validated.original_filename,
        media_type=validated.media_type.value,
        size_bytes=validated.size_bytes,
    )

    logger.info(
        "document_queued",
        document_id=document_id,
        media_type=validated.media_type.value,
        size_bytes=validated.size_bytes,
        pages=pages,
    )

    return UploadAccepted(
        document_id=document.id,
        status=DocumentStatus(document.status),
        original_filename=document.original_filename,
        size_bytes=document.size_bytes,
    )


@router.get("/documents", response_model=list[DocumentSummary], summary="List recent documents")
def list_documents(
    repository: Annotated[DocumentRepository, Depends(get_repository)],
    limit: int = 50,
) -> list[DocumentSummary]:
    limit = max(1, min(limit, 200))
    return [
        DocumentSummary(
            document_id=document.id,
            status=DocumentStatus(document.status),
            review_status=ReviewStatus(document.review_status),
            original_filename=document.original_filename,
            page_count=document.page_count,
            created_at=document.created_at,
        )
        for document in repository.list_recent(limit=limit)
    ]


@router.get(
    "/documents/{document_id}",
    response_model=DocumentResponse,
    summary="Document status and extraction result",
)
def get_document(
    document_id: str,
    repository: Annotated[DocumentRepository, Depends(get_repository)],
) -> DocumentResponse:
    return _to_response(_require(repository, document_id))


@router.get(
    "/documents/{document_id}/pages/{page_number}/image",
    summary="Rendered, orientation-corrected page image",
    response_class=FileResponse,
)
def get_page_image(
    document_id: str,
    page_number: int,
    repository: Annotated[DocumentRepository, Depends(get_repository)],
    storage: Annotated[DocumentStorage, Depends(get_storage)],
) -> FileResponse:
    """Serve the **corrected** page.

    Bounding boxes are expressed in the corrected frame, so serving the original
    upload here would misalign every overlay on a rotated scan.
    """
    _require(repository, document_id)
    path = storage.page_path(document_id, page_number)
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Page image not available yet.")
    return FileResponse(path, media_type="image/png")


@router.get("/documents/{document_id}/export", summary="Validated JSON export")
def export_document(
    document_id: str,
    repository: Annotated[DocumentRepository, Depends(get_repository)],
) -> JSONResponse:
    """Export the record with reviewer corrections resolved.

    Each field carries an ``effective_value`` so a consumer never reimplements
    the correction-precedence rule.
    """
    document = _require(repository, document_id)
    if document.extraction is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This document has no extraction result yet.",
        )

    invoice = InvoiceDocument.model_validate(document.extraction.payload)
    return JSONResponse(
        content={
            "document_id": document.id,
            "review_status": document.review_status,
            "exported_fields": export_payload(invoice),
        }
    )
