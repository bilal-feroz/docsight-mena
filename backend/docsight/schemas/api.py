"""Request and response models for the HTTP API.

Every response the client sees is defined here, so the wire contract is
reviewable in one file rather than inferred from route bodies.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from docsight.schemas.enums import DocumentStatus, ReviewStatus
from docsight.schemas.invoice import InvoiceDocument


class ErrorDetail(BaseModel):
    """The body of every error response.

    ``message`` is safe to display: it never contains a stack trace, a server
    path, a client filename or any document content.
    """

    code: str
    message: str
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class UploadAccepted(BaseModel):
    """``202`` body for a newly queued document."""

    document_id: str
    status: DocumentStatus
    original_filename: str
    size_bytes: int


class DocumentSummary(BaseModel):
    document_id: str
    status: DocumentStatus
    review_status: ReviewStatus
    original_filename: str
    page_count: int
    created_at: datetime


class DocumentResponse(BaseModel):
    """Full document state. ``result`` is ``null`` until processing completes."""

    model_config = ConfigDict(populate_by_name=True)

    document_id: str
    status: DocumentStatus
    review_status: ReviewStatus
    original_filename: str
    media_type: str
    size_bytes: int
    page_count: int
    timings_ms: dict[str, int] = Field(default_factory=dict)
    error: ErrorDetail | None = None
    created_at: datetime
    updated_at: datetime
    result: InvoiceDocument | None = None


class FieldCorrection(BaseModel):
    """One reviewer correction."""

    field_path: str = Field(min_length=1, max_length=128)
    """Dotted path: ``total_amount`` or ``line_items.0.unit_price``."""
    value: str | None = Field(default=None, max_length=2048)
    """The corrected text. ``null`` clears a wrongly-extracted field."""


class CorrectionRequest(BaseModel):
    corrections: list[FieldCorrection] = Field(min_length=1, max_length=200)


class CorrectionApplied(BaseModel):
    document_id: str
    applied: int
    review_status: ReviewStatus
    result: InvoiceDocument


class ReviewRequest(BaseModel):
    review_status: ReviewStatus


class HealthResponse(BaseModel):
    status: str


class ReadinessResponse(BaseModel):
    """Readiness deliberately exposes no version or dependency detail."""

    status: str
    database: bool
    ocr_provider_ready: bool
