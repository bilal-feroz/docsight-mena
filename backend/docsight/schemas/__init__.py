"""Typed models shared by the pipeline, the API, the generator and evaluation.

One vocabulary, defined once. The synthetic generator emits ``InvoiceDocument``
ground truth and the pipeline produces ``InvoiceDocument`` predictions, so the
evaluation harness compares like with like without a translation layer.
"""

from docsight.schemas.enums import (
    Currency,
    DocumentStatus,
    DocumentType,
    ExtractionMethod,
    Language,
    PipelineStage,
    ReviewStatus,
    Script,
    TextDirection,
)
from docsight.schemas.geometry import BoundingBox
from docsight.schemas.invoice import (
    REQUIRED_FIELDS,
    ExtractedField,
    InvoiceDocument,
    LineItem,
)
from docsight.schemas.ocr import OcrLine, OcrPage, OcrResult, OcrToken

__all__ = [
    "REQUIRED_FIELDS",
    "BoundingBox",
    "Currency",
    "DocumentStatus",
    "DocumentType",
    "ExtractedField",
    "ExtractionMethod",
    "InvoiceDocument",
    "Language",
    "LineItem",
    "OcrLine",
    "OcrPage",
    "OcrResult",
    "OcrToken",
    "PipelineStage",
    "ReviewStatus",
    "Script",
    "TextDirection",
]
