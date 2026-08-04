"""Human review: corrections and review status."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from docsight.api.corrections import UnknownFieldError, apply_correction
from docsight.api.deps import get_repository
from docsight.db import DocumentRepository
from docsight.db.models import Document
from docsight.logging import get_logger
from docsight.schemas.api import (
    CorrectionApplied,
    CorrectionRequest,
    DocumentResponse,
    ReviewRequest,
)
from docsight.schemas.enums import ReviewStatus
from docsight.schemas.invoice import InvoiceDocument

logger = get_logger(__name__)
router = APIRouter(tags=["review"])


def _require_extracted(repository: DocumentRepository, document_id: str) -> Document:
    document = repository.get(document_id)
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found.")
    if document.extraction is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This document has no extraction result yet.")
    return document


@router.patch(
    "/documents/{document_id}/fields",
    response_model=CorrectionApplied,
    summary="Submit reviewer corrections",
)
def submit_corrections(
    document_id: str,
    payload: CorrectionRequest,
    repository: Annotated[DocumentRepository, Depends(get_repository)],
) -> CorrectionApplied:
    """Apply corrections to extracted fields.

    Corrections are written to ``human_corrected_value`` and never overwrite the
    model's prediction, so the record keeps both. Every change is also appended
    to the ``corrections`` table, which is the audit trail that later answers
    "what did humans actually have to fix?".

    The whole request is applied or none of it is: an unknown field path fails
    the call rather than silently saving the rest, because a partially-applied
    correction set leaves the reviewer believing work was saved that was not.
    """
    document = _require_extracted(repository, document_id)
    assert document.extraction is not None  # narrowed by _require_extracted

    invoice = InvoiceDocument.model_validate(document.extraction.payload)
    pending: list[tuple[str, str | None, str | None]] = []

    for correction in payload.corrections:
        try:
            invoice, previous = apply_correction(
                invoice, field_path=correction.field_path, value=correction.value
            )
        except UnknownFieldError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
        pending.append((correction.field_path, previous, correction.value))

    for field_path, previous, new_value in pending:
        repository.record_correction(
            document, field_path=field_path, old_value=previous, new_value=new_value
        )

    repository.update_extraction_payload(document, invoice.model_dump(mode="json"))
    # Any correction means a human has looked at this document.
    if document.review_status == ReviewStatus.NOT_REVIEWED:
        repository.set_review_status(document, ReviewStatus.IN_REVIEW)

    logger.info("corrections_applied", document_id=document_id, count=len(pending))

    return CorrectionApplied(
        document_id=document.id,
        applied=len(pending),
        review_status=ReviewStatus(document.review_status),
        result=invoice,
    )


@router.post(
    "/documents/{document_id}/review",
    response_model=DocumentResponse,
    summary="Set the review status",
)
def set_review_status(
    document_id: str,
    payload: ReviewRequest,
    repository: Annotated[DocumentRepository, Depends(get_repository)],
) -> DocumentResponse:
    document = _require_extracted(repository, document_id)
    repository.set_review_status(document, payload.review_status)
    logger.info(
        "review_status_set", document_id=document_id, review_status=payload.review_status.value
    )

    from docsight.api.routes.documents import _to_response

    return _to_response(document)
