"""Rule-based invoice extraction.

The baseline. It exists before any learned model so that a learned model has
something to beat, and so that a low score can be attributed: run the same
extraction over oracle OCR and the difference isolates recognition quality from
rule quality (ADR-0003).
"""

from __future__ import annotations

from docsight.extract.confidence import score_document
from docsight.extract.fields import (
    SCALAR_FIELDS,
    extract_currency,
    extract_document_type,
    extract_scalar_field,
    extract_vendor_block,
)
from docsight.extract.line_items import extract_line_items
from docsight.extract.matching import LabelIndex
from docsight.schemas.enums import Language
from docsight.schemas.invoice import InvoiceDocument
from docsight.schemas.ocr import OcrPage, OcrResult
from docsight.text import detect_language
from docsight.text.reading_order import assemble_lines

__all__ = [
    "extract_invoice",
    "extract_invoice_from_page",
]


def _totals_boundary(index: LabelIndex) -> float | None:
    """Y coordinate where the summary block starts, if it can be located.

    Used to stop table parsing before the subtotal/VAT/total rows. Without it
    those lines parse as line items and the reconciliation check then fails on a
    document that was in fact read correctly.
    """
    candidates = [
        match.bbox.y0
        for name in ("subtotal", "total_amount")
        for match in index.candidates(name)[:1]
    ]
    return min(candidates) if candidates else None


def extract_invoice_from_page(
    page: OcrPage, *, review_threshold: float, pipeline_version: str = "0.1.0"
) -> InvoiceDocument:
    """Extract a full invoice record from one OCR page."""
    prepared = page if page.lines else assemble_lines(page)
    index = LabelIndex.build(prepared)

    scalars = {spec.name: extract_scalar_field(prepared, index, spec) for spec in SCALAR_FIELDS}
    vendor_name, vendor_address = extract_vendor_block(prepared, index)

    invoice = InvoiceDocument(
        document_type=extract_document_type(prepared),
        language=detect_language([token.text for token in prepared.tokens]),
        vendor_name=vendor_name,
        vendor_address=vendor_address,
        currency=extract_currency(prepared),
        line_items=extract_line_items(prepared, stop_below=_totals_boundary(index)),
        page_count=1,
        ocr_provider=prepared.provider,
        pipeline_version=pipeline_version,
        **scalars,  # type: ignore[arg-type]
    )

    return score_document(invoice, threshold=review_threshold)


def extract_invoice(
    result: OcrResult, *, review_threshold: float, pipeline_version: str = "0.1.0"
) -> InvoiceDocument:
    """Extract from a whole document.

    v0.1 extracts from the first page only and records the true page count.
    Multi-page stitching is out of scope and is stated as such rather than
    silently returning page-one data as if it were the whole document.
    """
    if not result.pages:
        return InvoiceDocument(ocr_provider=result.provider, pipeline_version=pipeline_version)

    invoice = extract_invoice_from_page(
        result.pages[0],
        review_threshold=review_threshold,
        pipeline_version=pipeline_version,
    )
    updates: dict[str, object] = {"page_count": result.page_count}
    if result.page_count > 1:
        updates["language"] = detect_language([token.text for token in result.all_tokens])
    return invoice.model_copy(update=updates)


def language_of(result: OcrResult) -> Language:
    return detect_language([token.text for token in result.all_tokens])
