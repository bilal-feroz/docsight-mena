"""The extracted invoice record.

Every field carries its own evidence: what the page said, what that normalises
to, how confident we are, which page it came from, where on that page, and how
it was found. A value without provenance is not useful to a reviewer, so the
schema makes provenance non-optional structurally.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, computed_field

from docsight.schemas.enums import (
    Currency,
    DocumentType,
    ExtractionMethod,
    Language,
    ReviewStatus,
)
from docsight.schemas.geometry import BoundingBox

# Fields that must be present for a document to be considered extracted at all.
# `extraction_confidence` is the minimum over these; see the note on that
# property for why a mean would be misleading.
REQUIRED_FIELDS: tuple[str, ...] = (
    "invoice_number",
    "issue_date",
    "currency",
    "total_amount",
)


class ExtractedField[T](BaseModel):
    """One extracted value plus the evidence supporting it.

    ``value`` and ``normalized_value`` are deliberately separate. A reviewer
    needs to see ``"١٢٬٤٥٠٫٠٠ د.إ"`` exactly as it appeared on the page to judge
    whether the read is right; the system needs ``Decimal("12450.00")`` to do
    arithmetic. Collapsing them loses one or the other.
    """

    value: str | None = None
    """Verbatim text as it appeared on the page, in logical order."""

    normalized_value: T | None = None
    """Canonical typed value: Decimal for money, date for dates, enum members."""

    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    page_number: int | None = Field(default=None, ge=1)
    bbox: BoundingBox | None = None
    extraction_method: ExtractionMethod = ExtractionMethod.NONE
    human_corrected_value: str | None = None
    needs_review: bool = False
    notes: list[str] = Field(default_factory=list)
    """Machine-readable observations, e.g. "subtotal + vat != total"."""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_present(self) -> bool:
        return self.value is not None or self.human_corrected_value is not None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_corrected(self) -> bool:
        return self.human_corrected_value is not None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def effective_value(self) -> str | None:
        """The human correction when present, otherwise the extracted value.

        A human correction always wins. A ``@computed_field`` so it is present
        on every serialised field, not just the export endpoint's hand-built
        payload — a client should never have to reimplement this precedence
        rule to show the right value during review, before export.
        """
        return self.human_corrected_value if self.is_corrected else self.value

    @computed_field  # type: ignore[prop-decorator]
    @property
    def has_evidence(self) -> bool:
        """True when this field can be pointed at on the page.

        Computed fields (e.g. a subtotal derived from line items) legitimately
        have no box; extracted fields with a value but no box are a bug, and the
        evaluation harness reports box validity for exactly this reason.
        """
        return self.bbox is not None and self.page_number is not None


class LineItem(BaseModel):
    """One row of the invoice's line-item table."""

    row_index: int = Field(ge=0)
    description: ExtractedField[str] = Field(default_factory=ExtractedField[str])
    quantity: ExtractedField[Decimal] = Field(default_factory=ExtractedField[Decimal])
    unit_price: ExtractedField[Decimal] = Field(default_factory=ExtractedField[Decimal])
    tax: ExtractedField[Decimal] = Field(default_factory=ExtractedField[Decimal])
    total: ExtractedField[Decimal] = Field(default_factory=ExtractedField[Decimal])

    @property
    def computed_total(self) -> Decimal | None:
        """``quantity * unit_price``, when both are known.

        Compared against the extracted ``total`` as an independent check on the
        OCR read — a dropped digit in a total usually breaks this equality.
        """
        qty = self.quantity.normalized_value
        price = self.unit_price.normalized_value
        if qty is None or price is None:
            return None
        return qty * price

    @property
    def fields(self) -> dict[str, ExtractedField[str] | ExtractedField[Decimal]]:
        return {
            "description": self.description,
            "quantity": self.quantity,
            "unit_price": self.unit_price,
            "tax": self.tax,
            "total": self.total,
        }


class InvoiceDocument(BaseModel):
    """The full structured extraction for one document."""

    # --- classification ---
    document_type: ExtractedField[DocumentType] = Field(
        default_factory=ExtractedField[DocumentType]
    )
    language: Language = Language.EN
    """Dominant script, detected from OCR token scripts rather than extracted
    from a labelled region — so it is a plain field with no box, not an
    ExtractedField pretending to have evidence."""

    # --- vendor ---
    vendor_name: ExtractedField[str] = Field(default_factory=ExtractedField[str])
    vendor_address: ExtractedField[str] = Field(default_factory=ExtractedField[str])
    vendor_tax_registration_number: ExtractedField[str] = Field(default_factory=ExtractedField[str])

    # --- customer ---
    customer_name: ExtractedField[str] = Field(default_factory=ExtractedField[str])

    # --- identifiers ---
    invoice_number: ExtractedField[str] = Field(default_factory=ExtractedField[str])
    purchase_order_number: ExtractedField[str] = Field(default_factory=ExtractedField[str])

    # --- dates ---
    issue_date: ExtractedField[date] = Field(default_factory=ExtractedField[date])
    due_date: ExtractedField[date] = Field(default_factory=ExtractedField[date])

    # --- money ---
    currency: ExtractedField[Currency] = Field(default_factory=ExtractedField[Currency])
    subtotal: ExtractedField[Decimal] = Field(default_factory=ExtractedField[Decimal])
    vat_amount: ExtractedField[Decimal] = Field(default_factory=ExtractedField[Decimal])
    total_amount: ExtractedField[Decimal] = Field(default_factory=ExtractedField[Decimal])
    payment_terms: ExtractedField[str] = Field(default_factory=ExtractedField[str])

    # --- table ---
    line_items: list[LineItem] = Field(default_factory=list)

    # --- review ---
    review_status: ReviewStatus = ReviewStatus.NOT_REVIEWED

    # --- provenance ---
    page_count: int = Field(default=1, ge=1)
    ocr_provider: str = ""
    pipeline_version: str = ""

    # -- scalar field access ------------------------------------------------

    def scalar_fields(self) -> dict[str, ExtractedField[object]]:
        """Every non-table extracted field, keyed by name.

        Used by confidence composition, review flagging and the evaluation
        harness, so that adding a field to the schema automatically includes it
        everywhere instead of requiring three separate list updates.
        """
        result: dict[str, ExtractedField[object]] = {}
        for name, value in self:
            if isinstance(value, ExtractedField):
                result[name] = value
        return result

    @computed_field  # type: ignore[prop-decorator]
    @property
    def extraction_confidence(self) -> float:
        """Minimum confidence across the required fields.

        Deliberately the minimum, not a mean. A mean over heterogeneous fields
        lets a badly-wrong total hide behind fifteen correct strings, which is
        exactly the fake precision this project is meant to avoid. Defined in
        docs/PRD.md and asserted in tests.

        Returns 0.0 when any required field is missing entirely.
        """
        confidences: list[float] = []
        for name in REQUIRED_FIELDS:
            field: ExtractedField[object] = getattr(self, name)
            if not field.is_present:
                return 0.0
            confidences.append(field.confidence)
        return min(confidences) if confidences else 0.0

    @computed_field  # type: ignore[prop-decorator]
    @property
    def fields_needing_review(self) -> list[str]:
        """Names of fields flagged for human review, table rows included."""
        flagged = [name for name, field in self.scalar_fields().items() if field.needs_review]
        for item in self.line_items:
            flagged.extend(
                f"line_items.{item.row_index}.{key}"
                for key, field in item.fields.items()
                if field.needs_review
            )
        return flagged

    # -- arithmetic ---------------------------------------------------------

    @property
    def arithmetic_is_consistent(self) -> bool | None:
        """Whether ``subtotal + vat == total``.

        ``None`` when any of the three is missing — genuinely unknown, which is
        different from inconsistent and must not be conflated with it.
        """
        subtotal = self.subtotal.normalized_value
        vat = self.vat_amount.normalized_value
        total = self.total_amount.normalized_value
        if subtotal is None or vat is None or total is None:
            return None
        return abs((subtotal + vat) - total) < Decimal("0.01")

    @property
    def line_items_reconcile(self) -> bool | None:
        """Whether the line-item totals sum to the subtotal."""
        subtotal = self.subtotal.normalized_value
        if subtotal is None or not self.line_items:
            return None
        totals = [item.total.normalized_value for item in self.line_items]
        if any(t is None for t in totals):
            return None
        return abs(sum(t for t in totals if t is not None) - subtotal) < Decimal("0.01")
