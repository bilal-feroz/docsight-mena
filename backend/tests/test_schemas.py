"""Tests for OCR and invoice schemas."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from docsight.schemas import (
    BoundingBox,
    Currency,
    ExtractedField,
    ExtractionMethod,
    InvoiceDocument,
    LineItem,
    OcrLine,
    OcrPage,
    OcrToken,
    Script,
    TextDirection,
)

PAGE_W, PAGE_H = 1240, 1754


def bbox(x0: float, y0: float, x1: float, y1: float) -> BoundingBox:
    return BoundingBox(x0=x0, y0=y0, x1=x1, y1=y1, page_width=PAGE_W, page_height=PAGE_H)


def token(text: str, x0: float, script: Script = Script.LATN, conf: float = 0.9) -> OcrToken:
    return OcrToken(
        text=text,
        normalized_text=text,
        confidence=conf,
        bbox=bbox(x0, 100, x0 + 80, 130),
        page_number=1,
        script=script,
    )


class TestOcrToken:
    def test_arabic_token_is_rtl(self) -> None:
        assert token("فاتورة", 10, Script.ARAB).direction == TextDirection.RTL

    def test_latin_token_is_ltr(self) -> None:
        assert token("INVOICE", 10, Script.LATN).direction == TextDirection.LTR

    def test_digit_token_is_ltr(self) -> None:
        """Numbers read left-to-right even inside Arabic text."""
        assert token("12450", 10, Script.DIGIT).direction == TextDirection.LTR

    def test_empty_text_rejected(self) -> None:
        with pytest.raises(ValidationError):
            OcrToken(text="", confidence=0.9, bbox=bbox(0, 0, 10, 10), page_number=1)

    @pytest.mark.parametrize("conf", [-0.1, 1.1])
    def test_confidence_bounds(self, conf: float) -> None:
        with pytest.raises(ValidationError):
            OcrToken(text="x", confidence=conf, bbox=bbox(0, 0, 10, 10), page_number=1)

    def test_page_number_is_one_based(self) -> None:
        with pytest.raises(ValidationError):
            OcrToken(text="x", confidence=0.9, bbox=bbox(0, 0, 10, 10), page_number=0)


class TestOcrLine:
    def test_text_joins_tokens_in_stored_order(self) -> None:
        line = OcrLine(tokens=[token("Invoice", 10), token("No", 100)], page_number=1)
        assert line.text == "Invoice No"

    def test_rtl_line_preserves_assembly_order(self) -> None:
        """Line assembly decides ordering once; the model joins blindly.

        For an RTL line the first token is the rightmost on the page, so the
        joined text reads correctly in logical order without any consumer
        re-deriving direction.
        """
        line = OcrLine(
            tokens=[token("المجموع", 900, Script.ARAB), token("الكلي", 800, Script.ARAB)],
            direction=TextDirection.RTL,
            page_number=1,
        )
        assert line.text == "المجموع الكلي"

    def test_confidence_is_minimum_not_mean(self) -> None:
        """A line is only as trustworthy as its worst token.

        Mirrors a real observation: 'VAT (5%): AED 592.86' was read as
        'VA7 (5%)...' - one bad token in an otherwise clean line.
        """
        line = OcrLine(
            tokens=[token("Total", 10, conf=0.99), token("592.86", 100, conf=0.61)],
            page_number=1,
        )
        assert line.confidence == pytest.approx(0.61)

    def test_bbox_spans_all_tokens(self) -> None:
        line = OcrLine(tokens=[token("A", 10), token("B", 300)], page_number=1)
        assert line.bbox.x0 == 10
        assert line.bbox.x1 == 380

    def test_empty_line_rejected(self) -> None:
        with pytest.raises(ValidationError):
            OcrLine(tokens=[], page_number=1)


class TestOcrPage:
    def test_empty_page(self) -> None:
        page = OcrPage(page_number=1, width=PAGE_W, height=PAGE_H)
        assert page.is_empty
        assert page.mean_confidence == 0.0

    def test_tokens_in_region(self) -> None:
        page = OcrPage(
            page_number=1,
            width=PAGE_W,
            height=PAGE_H,
            tokens=[token("A", 10), token("B", 500), token("C", 900)],
        )
        found = page.tokens_in(bbox(0, 90, 400, 140))
        assert [t.text for t in found] == ["A"]

    def test_mean_confidence(self) -> None:
        page = OcrPage(
            page_number=1,
            width=PAGE_W,
            height=PAGE_H,
            tokens=[token("A", 10, conf=0.8), token("B", 200, conf=0.6)],
        )
        assert page.mean_confidence == pytest.approx(0.7)


class TestExtractedField:
    def test_absent_field(self) -> None:
        field: ExtractedField[str] = ExtractedField()
        assert not field.is_present
        assert not field.is_corrected
        assert field.effective_value is None
        assert not field.has_evidence

    def test_extracted_field_with_evidence(self) -> None:
        field = ExtractedField[str](
            value="INV-2026-000417",
            normalized_value="INV-2026-000417",
            confidence=0.96,
            page_number=1,
            bbox=bbox(812, 214, 1064, 244),
            extraction_method=ExtractionMethod.LABEL_MATCH,
        )
        assert field.is_present
        assert field.has_evidence

    def test_human_correction_wins(self) -> None:
        """A reviewer's correction always overrides the extracted value."""
        field = ExtractedField[str](value="VA7", human_corrected_value="VAT")
        assert field.effective_value == "VAT"
        assert field.is_corrected

    def test_computed_field_has_no_evidence(self) -> None:
        """A derived value legitimately has no box - that is not a bug."""
        field = ExtractedField[Decimal](
            value="12450.00",
            normalized_value=Decimal("12450.00"),
            confidence=0.8,
            extraction_method=ExtractionMethod.COMPUTED,
        )
        assert field.is_present
        assert not field.has_evidence

    def test_typed_normalization_preserves_decimal_exactness(self) -> None:
        field = ExtractedField[Decimal](value="١٢٬٤٥٠٫٠٠", normalized_value=Decimal("12450.00"))
        assert field.normalized_value == Decimal("12450.00")
        assert field.value == "١٢٬٤٥٠٫٠٠"

    def test_date_field(self) -> None:
        field = ExtractedField[date](value="04/08/2026", normalized_value=date(2026, 8, 4))
        assert field.normalized_value == date(2026, 8, 4)


class TestLineItem:
    def test_computed_total(self) -> None:
        item = LineItem(
            row_index=0,
            quantity=ExtractedField[Decimal](normalized_value=Decimal("3")),
            unit_price=ExtractedField[Decimal](normalized_value=Decimal("1250.00")),
        )
        assert item.computed_total == Decimal("3750.00")

    def test_computed_total_none_when_incomplete(self) -> None:
        item = LineItem(
            row_index=0, quantity=ExtractedField[Decimal](normalized_value=Decimal("3"))
        )
        assert item.computed_total is None

    def test_computed_total_detects_dropped_digit(self) -> None:
        """A dropped digit in the OCR'd total breaks the arithmetic check.

        This is the independent signal that catches the '٤٥٠' -> '٤٥' class of
        error observed during probing.
        """
        item = LineItem(
            row_index=0,
            quantity=ExtractedField[Decimal](normalized_value=Decimal("3")),
            unit_price=ExtractedField[Decimal](normalized_value=Decimal("1250.00")),
            total=ExtractedField[Decimal](normalized_value=Decimal("375.00")),
        )
        assert item.computed_total != item.total.normalized_value


def _complete_invoice(**overrides: object) -> InvoiceDocument:
    defaults: dict[str, object] = {
        "invoice_number": ExtractedField[str](value="INV-1", confidence=0.9),
        "issue_date": ExtractedField[date](
            value="2026-08-04", normalized_value=date(2026, 8, 4), confidence=0.85
        ),
        "currency": ExtractedField[Currency](
            value="AED", normalized_value=Currency.AED, confidence=0.95
        ),
        "total_amount": ExtractedField[Decimal](
            value="12450.00", normalized_value=Decimal("12450.00"), confidence=0.7
        ),
    }
    return InvoiceDocument(**{**defaults, **overrides})  # type: ignore[arg-type]


class TestExtractionConfidence:
    def test_is_minimum_over_required_fields(self) -> None:
        """Minimum, not mean.

        Defined in docs/PRD.md: a mean would let a badly-wrong total hide behind
        correct strings. Here the weakest required field is total_amount at 0.7.
        """
        assert _complete_invoice().extraction_confidence == pytest.approx(0.7)

    def test_zero_when_a_required_field_is_missing(self) -> None:
        invoice = _complete_invoice(total_amount=ExtractedField[Decimal]())
        assert invoice.extraction_confidence == 0.0

    def test_empty_invoice_scores_zero(self) -> None:
        assert InvoiceDocument().extraction_confidence == 0.0

    def test_high_confidence_optional_fields_do_not_inflate_score(self) -> None:
        """Adding perfect optional fields must not raise the score."""
        invoice = _complete_invoice(
            vendor_name=ExtractedField[str](value="Acme", confidence=1.0),
            payment_terms=ExtractedField[str](value="Net 30", confidence=1.0),
        )
        assert invoice.extraction_confidence == pytest.approx(0.7)


class TestArithmeticValidation:
    def test_consistent(self) -> None:
        invoice = _complete_invoice(
            subtotal=ExtractedField[Decimal](normalized_value=Decimal("11857.14")),
            vat_amount=ExtractedField[Decimal](normalized_value=Decimal("592.86")),
            total_amount=ExtractedField[Decimal](
                normalized_value=Decimal("12450.00"), value="12450.00", confidence=0.9
            ),
        )
        assert invoice.arithmetic_is_consistent is True

    def test_inconsistent(self) -> None:
        invoice = _complete_invoice(
            subtotal=ExtractedField[Decimal](normalized_value=Decimal("11857.14")),
            vat_amount=ExtractedField[Decimal](normalized_value=Decimal("59.286")),
            total_amount=ExtractedField[Decimal](
                normalized_value=Decimal("12450.00"), value="12450.00", confidence=0.9
            ),
        )
        assert invoice.arithmetic_is_consistent is False

    def test_unknown_is_none_not_false(self) -> None:
        """Missing data is not the same as inconsistent data.

        Conflating them would flag every partially-extracted document as
        arithmetically broken.
        """
        assert _complete_invoice().arithmetic_is_consistent is None

    def test_line_items_reconcile(self) -> None:
        invoice = _complete_invoice(
            subtotal=ExtractedField[Decimal](normalized_value=Decimal("3750.00")),
            line_items=[
                LineItem(
                    row_index=0,
                    total=ExtractedField[Decimal](normalized_value=Decimal("1250.00")),
                ),
                LineItem(
                    row_index=1,
                    total=ExtractedField[Decimal](normalized_value=Decimal("2500.00")),
                ),
            ],
        )
        assert invoice.line_items_reconcile is True

    def test_line_items_reconcile_none_without_items(self) -> None:
        invoice = _complete_invoice(
            subtotal=ExtractedField[Decimal](normalized_value=Decimal("3750.00"))
        )
        assert invoice.line_items_reconcile is None


class TestReviewFlagging:
    def test_collects_scalar_and_line_item_fields(self) -> None:
        invoice = _complete_invoice(
            vendor_name=ExtractedField[str](value="Acme", confidence=0.4, needs_review=True),
            line_items=[
                LineItem(
                    row_index=0,
                    unit_price=ExtractedField[Decimal](
                        value="125", confidence=0.3, needs_review=True
                    ),
                )
            ],
        )
        assert set(invoice.fields_needing_review) == {
            "vendor_name",
            "line_items.0.unit_price",
        }

    def test_nothing_flagged_by_default(self) -> None:
        assert _complete_invoice().fields_needing_review == []

    def test_scalar_fields_discovers_every_extracted_field(self) -> None:
        """Adding a field to the schema must include it everywhere automatically."""
        names = InvoiceDocument().scalar_fields().keys()
        assert {
            "invoice_number",
            "vendor_tax_registration_number",
            "purchase_order_number",
            "vat_amount",
            "payment_terms",
            "due_date",
        } <= set(names)
        assert "language" not in names  # plain field, no evidence
        assert "line_items" not in names  # table, handled separately


class TestSerialization:
    def test_invoice_round_trip(self) -> None:
        original = _complete_invoice(
            subtotal=ExtractedField[Decimal](normalized_value=Decimal("11857.14")),
            vat_amount=ExtractedField[Decimal](normalized_value=Decimal("592.86")),
        )
        restored = InvoiceDocument.model_validate_json(original.model_dump_json())
        assert restored.total_amount.normalized_value == Decimal("12450.00")
        assert restored.issue_date.normalized_value == date(2026, 8, 4)
        assert restored.currency.normalized_value == Currency.AED

    def test_decimal_survives_json_without_float_error(self) -> None:
        """Money must not round-trip through a float.

        0.1 + 0.2 problems in an invoice total are unacceptable, so Decimal is
        serialised as a string rather than a JSON number.
        """
        field = ExtractedField[Decimal](normalized_value=Decimal("12450.07"))
        restored = ExtractedField[Decimal].model_validate_json(field.model_dump_json())
        assert restored.normalized_value == Decimal("12450.07")

    def test_computed_fields_are_serialized(self) -> None:
        payload = _complete_invoice().model_dump()
        assert payload["extraction_confidence"] == pytest.approx(0.7)
        assert payload["fields_needing_review"] == []

    def test_arabic_survives_round_trip(self) -> None:
        field = ExtractedField[str](value="المجموع الكلي")
        restored = ExtractedField[str].model_validate_json(field.model_dump_json())
        assert restored.value == "المجموع الكلي"
