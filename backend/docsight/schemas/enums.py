"""Closed vocabularies.

All string enums, so they serialise to readable JSON and round-trip without a
custom encoder.
"""

from __future__ import annotations

from enum import StrEnum


class Currency(StrEnum):
    """ISO 4217 codes supported in v0.1.

    Deliberately closed rather than a free-text string: an unrecognised currency
    is an extraction failure worth surfacing, not a value to pass through.
    """

    AED = "AED"
    SAR = "SAR"
    USD = "USD"


class DocumentType(StrEnum):
    TAX_INVOICE = "tax_invoice"
    PROFORMA_INVOICE = "proforma_invoice"
    PURCHASE_ORDER = "purchase_order"
    RECEIPT = "receipt"
    CREDIT_NOTE = "credit_note"
    UNKNOWN = "unknown"


class Language(StrEnum):
    """Dominant script of a document.

    ``MIXED`` is a first-class value, not a fallback: bilingual Arabic-English
    invoices are the primary case for this project, and evaluation reports every
    metric separately for ``AR``, ``EN`` and ``MIXED``.
    """

    AR = "ar"
    EN = "en"
    MIXED = "mixed"


class Script(StrEnum):
    """Script of an individual token."""

    ARAB = "arab"
    LATN = "latn"
    DIGIT = "digit"
    MIXED = "mixed"
    OTHER = "other"


class TextDirection(StrEnum):
    RTL = "rtl"
    LTR = "ltr"


class ExtractionMethod(StrEnum):
    """How a field's value was obtained.

    Recorded per field so the evaluation harness can report accuracy *by method*
    — which is what tells you whether spatial reasoning is earning its
    complexity over plain label matching.
    """

    LABEL_MATCH = "label_match"
    REGEX = "regex"
    SPATIAL = "spatial"
    COMPUTED = "computed"
    ORACLE = "oracle"
    HUMAN = "human"
    NONE = "none"


class ReviewStatus(StrEnum):
    NOT_REVIEWED = "not_reviewed"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class DocumentStatus(StrEnum):
    """Lifecycle of a processing job."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class PipelineStage(StrEnum):
    """Stages timed individually.

    Per-stage timing is what makes latency numbers actionable: knowing the
    pipeline takes 28 s is useless, knowing 27.6 s of it is OCR is not.
    """

    VALIDATE = "validate"
    RENDER = "render"
    ORIENT = "orient"
    ENHANCE = "enhance"
    OCR = "ocr"
    NORMALIZE = "normalize"
    READING_ORDER = "reading_order"
    EXTRACT = "extract"
    CONFIDENCE = "confidence"
