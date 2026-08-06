"""Tests for rule-based extraction, end to end against generator ground truth.

Run over the ``oracle`` OCR provider, which supplies perfect recognition. That
isolates what is being measured: with perfect input these numbers are the
ceiling of the *rules*, and any shortfall against real OCR is attributable to
recognition rather than to extraction logic (ADR-0003).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from docsight.extract import extract_invoice_from_page
from docsight.extract.fields import FieldSpec, extract_scalar_field, extract_vendor_block
from docsight.extract.labels import FIELD_LABELS
from docsight.extract.matching import LabelIndex
from docsight.ocr import OracleOcrProvider
from docsight.pages import PageImage
from docsight.schemas.enums import Currency, DocumentType, ExtractionMethod, Language
from docsight.schemas.geometry import BoundingBox
from docsight.schemas.invoice import ExtractedField, InvoiceDocument
from docsight.schemas.ocr import OcrLine, OcrPage, OcrToken
from docsight.text import detect_script, normalize_text
from docsight.text.reading_order import assemble_lines, line_direction
from synthetic.fonts import DEV_FONTS, FontsMissingError, require_fonts
from synthetic.generate import GeneratedDocument, generate_document

ALL_LANGUAGES = [Language.EN, Language.AR, Language.MIXED]

COMPARED_FIELDS = (
    "document_type",
    "invoice_number",
    "purchase_order_number",
    "issue_date",
    "due_date",
    "vendor_tax_registration_number",
    "customer_name",
    "subtotal",
    "vat_amount",
    "total_amount",
    "payment_terms",
    "vendor_name",
    "vendor_address",
    "currency",
)


@pytest.fixture(scope="session", autouse=True)
def _require_fonts() -> None:
    try:
        require_fonts(DEV_FONTS)
    except FontsMissingError as exc:
        pytest.skip(str(exc))


def _extract(seed: int, language: Language) -> tuple[InvoiceDocument, GeneratedDocument]:
    document = generate_document(seed, language=language)
    page = PageImage(image=document.image, page_number=1, source_id=document.spec.doc_id)
    ocr = OracleOcrProvider.from_tokens(document.spec.doc_id, document.tokens).read_page(page)
    return extract_invoice_from_page(ocr, review_threshold=0.75), document


class TestFieldAccuracy:
    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    @pytest.mark.parametrize("seed", [42, 43, 44, 45])
    def test_every_field_matches_ground_truth(self, language: Language, seed: int) -> None:
        extracted, document = _extract(seed, language)
        truth = document.ground_truth

        mismatches = [
            f"{name}: got {getattr(extracted, name).normalized_value!r}, "
            f"expected {getattr(truth, name).normalized_value!r}"
            for name in COMPARED_FIELDS
            if str(getattr(extracted, name).normalized_value)
            != str(getattr(truth, name).normalized_value)
        ]
        assert not mismatches, "; ".join(mismatches)

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_language_is_detected(self, language: Language) -> None:
        extracted, _ = _extract(42, language)
        assert extracted.language == language

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_document_type_is_classified(self, language: Language) -> None:
        extracted, _ = _extract(42, language)
        assert extracted.document_type.normalized_value == DocumentType.TAX_INVOICE

    @pytest.mark.parametrize("currency", list(Currency))
    def test_currency_comes_from_the_amounts_not_the_address(self, currency: Currency) -> None:
        """A Riyadh address on a USD invoice must not yield SAR."""
        document = generate_document(48, language=Language.EN, currency=currency)
        page = PageImage(image=document.image, page_number=1, source_id=document.spec.doc_id)
        ocr = OracleOcrProvider.from_tokens(document.spec.doc_id, document.tokens).read_page(page)
        extracted = extract_invoice_from_page(ocr, review_threshold=0.75)
        assert extracted.currency.normalized_value == currency


class TestEvidence:
    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_every_extracted_field_carries_a_box(self, language: Language) -> None:
        """The product claims bounding-box evidence, so an unevidenced value is
        a defect, not a detail."""
        extracted, _ = _extract(42, language)
        for name, field in extracted.scalar_fields().items():
            if field.is_present:
                assert field.has_evidence, f"{name} has a value but no bounding box"

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_boxes_lie_within_the_page(self, language: Language) -> None:
        extracted, document = _extract(42, language)
        width, height = document.image.size
        for name, field in extracted.scalar_fields().items():
            if field.bbox is None:
                continue
            assert field.bbox.x1 <= width, f"{name} overflows the page width"
            assert field.bbox.y1 <= height, f"{name} overflows the page height"

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_field_boxes_overlap_ground_truth(self, language: Language) -> None:
        """Evidence must point at the right region, not merely somewhere."""
        extracted, document = _extract(42, language)
        truth = document.ground_truth

        for name in ("invoice_number", "total_amount", "issue_date"):
            predicted = getattr(extracted, name).bbox
            expected = getattr(truth, name).bbox
            assert predicted is not None, f"{name} has no predicted box"
            assert expected is not None, f"{name} has no ground-truth box"
            assert predicted.iou(expected) > 0.5, f"{name} box does not overlap ground truth"

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_extraction_method_is_recorded(self, language: Language) -> None:
        extracted, _ = _extract(42, language)
        assert extracted.invoice_number.extraction_method == ExtractionMethod.LABEL_MATCH
        # The vendor block is positional, and says so, so evaluation can report
        # accuracy by method.
        assert extracted.vendor_name.extraction_method == ExtractionMethod.SPATIAL


class TestLineItems:
    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_row_count_matches(self, language: Language) -> None:
        extracted, document = _extract(43, language)
        assert len(extracted.line_items) == len(document.ground_truth.line_items)

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_cells_match_ground_truth(self, language: Language) -> None:
        extracted, document = _extract(43, language)
        for got, expected in zip(
            extracted.line_items, document.ground_truth.line_items, strict=True
        ):
            for key in ("quantity", "unit_price", "tax", "total"):
                assert str(got.fields[key].normalized_value) == str(
                    expected.fields[key].normalized_value
                ), f"row {got.row_index} cell {key}"

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_summary_rows_are_not_parsed_as_line_items(self, language: Language) -> None:
        """Without the totals boundary the subtotal/VAT/total rows become items
        and reconciliation fails on a correctly-read document."""
        extracted, document = _extract(43, language)
        assert len(extracted.line_items) == len(document.ground_truth.line_items)
        assert extracted.line_items_reconcile is True


class TestValidationAndReview:
    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_arithmetic_is_consistent_on_clean_input(self, language: Language) -> None:
        extracted, _ = _extract(42, language)
        assert extracted.arithmetic_is_consistent is True

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_nothing_is_flagged_on_perfect_ocr(self, language: Language) -> None:
        """With oracle OCR and consistent arithmetic, review should be quiet.

        A baseline that flags everything would be useless to a reviewer.
        """
        extracted, _ = _extract(42, language)
        assert extracted.fields_needing_review == []

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_confidence_is_high_on_perfect_ocr(self, language: Language) -> None:
        extracted, _ = _extract(42, language)
        assert extracted.extraction_confidence > 0.75

    def test_inconsistent_arithmetic_lowers_confidence_and_flags(self) -> None:
        """The independent signal that catches a misread amount whatever the
        recogniser reported."""
        from decimal import Decimal

        from docsight.extract.confidence import score_document
        from docsight.schemas.invoice import ExtractedField

        broken = InvoiceDocument(
            invoice_number=ExtractedField[str](value="INV-1", confidence=0.99),
            subtotal=ExtractedField[Decimal](
                value="100.00", normalized_value=Decimal("100.00"), confidence=0.99
            ),
            vat_amount=ExtractedField[Decimal](
                value="5.00", normalized_value=Decimal("5.00"), confidence=0.99
            ),
            total_amount=ExtractedField[Decimal](
                value="999.00", normalized_value=Decimal("999.00"), confidence=0.99
            ),
        )
        scored = score_document(broken, threshold=0.75)

        assert scored.arithmetic_is_consistent is False
        assert scored.total_amount.confidence < 0.99
        assert "total_amount" in scored.fields_needing_review
        assert any("INCONSISTENT" in note for note in scored.total_amount.notes)

    def test_unparseable_value_is_always_flagged(self) -> None:
        """A value that cannot be normalized is unusable however confidently
        it was read."""
        from decimal import Decimal

        from docsight.extract.confidence import flag_for_review
        from docsight.schemas.invoice import ExtractedField

        invoice = InvoiceDocument(
            total_amount=ExtractedField[Decimal](value="not a number", confidence=1.0)
        )
        flagged = flag_for_review(invoice, threshold=0.5)
        assert "total_amount" in flagged.fields_needing_review


class TestLabelMatching:
    def test_bilingual_label_is_absorbed_whole(self) -> None:
        """'Invoice No. / رقم الفاتورة:' is one label, not a label plus a value."""
        document = generate_document(42, language=Language.MIXED)
        page = PageImage(image=document.image, page_number=1, source_id=document.spec.doc_id)
        ocr = assemble_lines(
            OracleOcrProvider.from_tokens(document.spec.doc_id, document.tokens).read_page(page)
        )
        index = LabelIndex.build(ocr)

        match = index.candidates("invoice_number")[0]
        value = " ".join(token.text for token in index.value_tokens(match))
        assert value.strip() == document.ground_truth.invoice_number.value

    def test_two_fields_on_one_line_do_not_bleed(self) -> None:
        """TRN and Due Date share a visual line on an A4 invoice."""
        extracted, document = _extract(42, Language.EN)
        assert (
            extracted.vendor_tax_registration_number.normalized_value
            == document.ground_truth.vendor_tax_registration_number.normalized_value
        )
        assert "Due" not in str(extracted.vendor_tax_registration_number.value)

    def test_value_matching_label_vocabulary_survives(self) -> None:
        """'Due on receipt' as a payment term collides with the 'Due On' label
        and must not be truncated away."""
        document = generate_document(43, language=Language.EN)
        page = PageImage(image=document.image, page_number=1, source_id=document.spec.doc_id)
        ocr = OracleOcrProvider.from_tokens(document.spec.doc_id, document.tokens).read_page(page)
        extracted = extract_invoice_from_page(ocr, review_threshold=0.75)
        assert (
            extracted.payment_terms.normalized_value
            == document.ground_truth.payment_terms.normalized_value
        )


def _page_from_lines(lines: list[list[str]], *, width: int = 1240, height: int = 1754) -> OcrPage:
    """Build a page from literal token text already in **logical** order.

    Hand-built rather than generated because these tests pin down *specific*
    token sequences observed on real and oracle output — the exact position of
    `(5%)` relative to the currency word and the amount — which the generator
    produces only incidentally and could change under it.

    Lines are constructed directly rather than through `assemble_lines`, so the
    input is stated rather than derived: bidi reordering is the subject of its
    own tests, and routing through it here would make a reading-order regression
    look like a VAT regression. Boxes are laid out with a uniform small gap, the
    geometry of a label sitting beside its own value, which is what
    `LabelIndex.value_tokens` reads; the gap test there is direction-agnostic.
    """
    all_tokens: list[OcrToken] = []
    ocr_lines: list[OcrLine] = []

    for row, texts in enumerate(lines):
        y0 = 100.0 + row * 40.0
        x = 70.0
        line_tokens: list[OcrToken] = []
        for text in texts:
            x1 = x + 12.0 * len(text) + 10.0
            line_tokens.append(
                OcrToken(
                    text=text,
                    normalized_text=normalize_text(text),
                    confidence=0.9,
                    bbox=BoundingBox(
                        x0=x, y0=y0, x1=x1, y1=y0 + 24.0, page_width=width, page_height=height
                    ),
                    page_number=1,
                    script=detect_script(text),
                )
            )
            x = x1 + 12.0
        all_tokens.extend(line_tokens)
        ocr_lines.append(
            OcrLine(
                tokens=line_tokens,
                direction=line_direction(line_tokens),
                page_number=1,
            )
        )

    return OcrPage(
        page_number=1,
        width=width,
        height=height,
        tokens=all_tokens,
        lines=ocr_lines,
        provider="test",
    )


def _decimal_field(page: OcrPage, name: str) -> ExtractedField[object]:
    """Resolve one decimal field from a hand-built page."""
    return extract_scalar_field(page, LabelIndex.build(page), FieldSpec(name, "decimal"))


class TestVatLineParsing:
    """A VAT rate printed beside the amount is a rate, not the amount.

    Every token sequence below was observed on the evaluation corpus with
    *perfect* (oracle) OCR, so these are extraction-rule defects, not
    recognition defects. Before this was handled, every mixed-language document
    with a non-zero rate reported its VAT amount as `5`.
    """

    def test_english_rate_suffix(self) -> None:
        page = _page_from_lines([["VAT", "(5%)", "AED", "8,217.18"]])
        field = _decimal_field(page, "vat_amount")
        assert field.normalized_value == Decimal("8217.18")

    def test_arabic_rate_after_the_amount(self) -> None:
        """Arabic-only layout: `ضريبة القيمة المضافة SAR 24,901.43 (15%)`."""
        page = _page_from_lines([["ضريبة", "القيمة", "المضافة", "SAR", "24,901.43", "(15%)"]])
        field = _decimal_field(page, "vat_amount")
        assert field.normalized_value == Decimal("24901.43")

    def test_bilingual_rate_before_the_amount(self) -> None:
        """The measured failure: the rate leads the value region on a bilingual
        label, so the first number in it is the rate."""
        page = _page_from_lines(
            [["VAT", "/", "ضريبة", "القيمة", "المضافة", "(5%)", "AED", "8,217.18"]]
        )
        field = _decimal_field(page, "vat_amount")
        assert field.normalized_value == Decimal("8217.18")
        assert field.normalized_value != Decimal("5")

    def test_bilingual_zero_rate_with_the_amount_inside_the_label(self) -> None:
        """`eval-mixed-001`: reading order interleaves the amount into the
        Arabic half of the label, which the absorber must not swallow."""
        page = _page_from_lines([["VAT", "/", "ضريبة", "القيمة", "0.00", "المضافة", "USD"]])
        field = _decimal_field(page, "vat_amount")
        assert field.normalized_value == Decimal("0.00")

    def test_arabic_rate_annotation_with_arabic_digits(self) -> None:
        page = _page_from_lines([["ضريبة", "القيمة", "المضافة", "(١٥٪)", "٢٤٬٩٠١٫٤٣"]])
        field = _decimal_field(page, "vat_amount")
        assert field.normalized_value == Decimal("24901.43")

    def test_misread_currency_word_is_skipped(self) -> None:
        """EasyOCR reads `SAR` as `$4R`; its `4` was the extracted amount."""
        page = _page_from_lines([["Subtotal", "$4R", "145,503.", "00"]])
        field = _decimal_field(page, "subtotal")
        assert field.normalized_value == Decimal("145503.00")

    def test_rate_is_recorded_as_evidence_not_discarded(self) -> None:
        page = _page_from_lines(
            [["VAT", "/", "ضريبة", "القيمة", "المضافة", "(5%)", "AED", "8,217.18"]]
        )
        field = _decimal_field(page, "vat_amount")
        assert any("5% rate annotation" in note for note in field.notes)

    def test_original_region_and_box_are_preserved(self) -> None:
        """Narrowing to the amount must not cost the reviewer the evidence."""
        page = _page_from_lines(
            [["VAT", "/", "ضريبة", "القيمة", "المضافة", "(5%)", "AED", "8,217.18"]]
        )
        field = _decimal_field(page, "vat_amount")
        assert field.bbox is not None
        assert field.page_number == 1
        assert any("(5%) AED 8,217.18" in note for note in field.notes)

    def test_a_rate_alone_is_never_an_amount(self) -> None:
        """With no money on the line the field is absent, not `5`."""
        page = _page_from_lines([["VAT", "/", "ضريبة", "القيمة", "المضافة", "(5%)"]])
        field = _decimal_field(page, "vat_amount")
        assert field.normalized_value is None


class TestBilingualTokenFusion:
    """EasyOCR returns a bilingual label as ONE token on every mixed document.

    Verified against the real pipeline: ``"Bill To فاتورة إلى"`` is a single
    detection on all 12 mixed-language documents in eval-corpus-v2. Before this
    fix, the window matcher could only test it as one over-long string against
    each spelling and never cleared the fuzzy threshold, so `customer_name`
    fell through to a false match elsewhere, which in turn corrupted
    `vendor_name`/`vendor_address` (their search region is anchored on
    `customer_name`'s match position) and `payment_terms` never matched at
    all. See docs/... reports/evaluation/arabic-failure-taxonomy.md, Category 1.
    """

    def test_fused_bilingual_label_resolves_the_real_value(self) -> None:
        page = _page_from_lines(
            [
                ["Bill To فاتورة إلى"],
                ["القابضة", "الكثبان", "الفضية"],
            ]
        )
        index = LabelIndex.build(page)
        field = extract_scalar_field(
            page, index, FieldSpec("customer_name", "text", block_label=True)
        )
        assert field.normalized_value == "القابضة الكثبان الفضية"

    def test_fused_label_match_scores_the_full_bilingual_pair(self) -> None:
        page = _page_from_lines([["Bill To فاتورة إلى"]])
        index = LabelIndex.build(page)
        candidates = index.candidates("customer_name")
        assert candidates
        assert candidates[0].score == 100.0

    def test_original_ocr_text_is_preserved(self) -> None:
        """The fused token's raw text is untouched; only matching sees the split."""
        page = _page_from_lines([["Bill To فاتورة إلى"]])
        assert page.lines[0].tokens[0].text == "Bill To فاتورة إلى"

    def test_bounding_box_still_covers_the_fused_token(self) -> None:
        page = _page_from_lines([["Bill To فاتورة إلى"], ["القابضة", "الكثبان", "الفضية"]])
        index = LabelIndex.build(page)
        match = index.candidates("customer_name")[0]
        assert match.bbox == page.lines[0].tokens[0].bbox

    def test_identifier_tokens_are_not_split(self) -> None:
        """Digits and dashes never make a token 'mixed'; nothing to recover."""
        page = _page_from_lines([["INV-2026-123456"]])
        index = LabelIndex.build(page)
        for field_name in ("invoice_number", "customer_name", "vat_amount", "due_date"):
            assert index.candidates(field_name) == []

    def test_a_nonsense_mixed_token_matches_nothing(self) -> None:
        """Mixing scripts is necessary but not sufficient - the halves still
        have to mean something."""
        page = _page_from_lines([["Falcon شاهين"]])
        index = LabelIndex.build(page)
        for field_name in FIELD_LABELS:
            assert index.candidates(field_name) == []

    def test_separate_tokens_spanning_scripts_are_not_treated_as_fused(self) -> None:
        """The over-absorption regression this fix must not reintroduce.

        `"Subtotal المجموع الفرعي AED 164,343.50"` mixes scripts in aggregate
        across FIVE separate tokens, not one fused token. Splitting the whole
        multi-token window would let the internal match on `"المجموع الفرعي"`
        credit the entire window - swallowing the amount into the label span
        and leaving the field unparseable. Multi-token windows already find
        the correct boundary through the ordinary start/size search and must
        never take the single-token fallback.
        """
        page = _page_from_lines([["Subtotal", "المجموع", "الفرعي", "AED", "164,343.50"]])
        field = _decimal_field(page, "subtotal")
        assert field.normalized_value == Decimal("164343.50")

    def test_vendor_block_title_row_is_not_mistaken_for_vendor_content(self) -> None:
        """The title is also a fused bilingual token ('TAX INVOICE / فاتورة
        ضريبية'), and `extract_vendor_block` assumes the FIRST qualifying row
        is always the title. Before treating MIXED-script tokens as textual,
        the fused title failed to qualify as a row at all, so 'skip the
        title' silently skipped the vendor name instead - vendor_name got the
        address, and vendor_address had nothing left.
        """
        page = _page_from_lines(
            [
                ["TAX INVOICE فاتورة ضريبية"],
                ["Falcon", "Bay", "Logistics"],
                ["367", "Sheikh", "Zayed", "Road"],
                ["Bill", "To"],
            ]
        )
        index = LabelIndex.build(page)
        name, address = extract_vendor_block(page, index)
        assert name.normalized_value == "Falcon Bay Logistics"
        assert address.normalized_value == "367 Sheikh Zayed Road"

    def test_english_only_page_is_unaffected(self) -> None:
        """No mixed-script token ever appears on an English page; the fix must
        be a no-op there."""
        page = _page_from_lines([["Bill", "To"], ["Blue", "Harbour", "Group"]])
        index = LabelIndex.build(page)
        field = extract_scalar_field(
            page, index, FieldSpec("customer_name", "text", block_label=True)
        )
        assert field.normalized_value == "Blue Harbour Group"

    def test_arabic_only_page_is_unaffected(self) -> None:
        """No mixed-script token ever appears on an Arabic-only page either."""
        page = _page_from_lines([["فاتورة", "إلى"], ["مؤسسة", "رياح", "الشمال"]])
        index = LabelIndex.build(page)
        field = extract_scalar_field(
            page, index, FieldSpec("customer_name", "text", block_label=True)
        )
        assert field.normalized_value == "مؤسسة رياح الشمال"


def _identifier_field(page: OcrPage, name: str) -> ExtractedField[object]:
    return extract_scalar_field(page, LabelIndex.build(page), FieldSpec(name, "identifier"))


class TestIdentifierLeadingCharacterConfusion:
    """EasyOCR reads the capital I opening ``INV-`` as ``[``, and the letter O
    opening ``PO-`` as ``0`` - consistently, in Arabic, English and mixed
    documents alike. Verified against the real pipeline on eval-corpus-v2:
    12/12 Arabic and 12/12 mixed ``invoice_number`` values, and several
    English ones, differ from ground truth only in this one leading
    character, at confidence 0.67-0.99. See
    reports/evaluation/arabic-failure-taxonomy.md, Category 3.
    """

    def test_bracket_for_capital_i_is_corrected(self) -> None:
        page = _page_from_lines([["Invoice", "No.", "[NV-2026-296984"]])
        field = _identifier_field(page, "invoice_number")
        assert field.normalized_value == "INV-2026-296984"

    def test_pipe_for_capital_i_is_corrected(self) -> None:
        page = _page_from_lines([["Invoice", "No.", "|NV-2026-296984"]])
        field = _identifier_field(page, "invoice_number")
        assert field.normalized_value == "INV-2026-296984"

    def test_zero_for_letter_o_is_corrected(self) -> None:
        page = _page_from_lines([["PO", "Number", "P0-2026-0154"]])
        field = _identifier_field(page, "purchase_order_number")
        assert field.normalized_value == "PO-2026-0154"

    def test_original_ocr_text_is_preserved(self) -> None:
        """`value` keeps the raw OCR text; only `normalized_value` is corrected."""
        page = _page_from_lines([["Invoice", "No.", "[NV-2026-296984"]])
        field = _identifier_field(page, "invoice_number")
        assert field.value == "[NV-2026-296984"
        assert field.normalized_value == "INV-2026-296984"
        assert any("corrected" in note for note in field.notes)

    def test_a_correct_identifier_is_reported_unchanged(self) -> None:
        page = _page_from_lines([["Invoice", "No.", "INV-2026-123456"]])
        field = _identifier_field(page, "invoice_number")
        assert field.value == "INV-2026-123456"
        assert field.normalized_value == "INV-2026-123456"
        assert not any("corrected" in note for note in field.notes)

    def test_pure_digit_trn_is_never_touched(self) -> None:
        """A TRN has no letter-prefix at all; the digits are the whole answer."""
        page = _page_from_lines([["TRN", "336916494971273"]])
        field = _identifier_field(page, "vendor_tax_registration_number")
        assert field.normalized_value == "336916494971273"

    def test_a_dashless_contaminated_value_is_left_alone(self) -> None:
        """The counterexample this fix must not reintroduce.

        Measured: `vendor_tax_registration_number` occasionally grabs the
        wrong line entirely and resolves to `"Due Date:  28/06/2026"` — a
        pre-existing, unrelated defect. That string has no dash, so an
        earlier version of this fix treated the WHOLE phrase as "the prefix"
        and rewrote every `0` to `O`, corrupting an already-wrong value
        (`28/06/2026` -> `28/O6/2O26`) instead of leaving it alone. The dash
        requirement means this never engages without a genuine
        `PREFIX-YEAR-SERIAL` shape.
        """
        page = _page_from_lines([["TRN", "Due Date:  28/06/2026"]])
        field = _identifier_field(page, "vendor_tax_registration_number")
        assert field.normalized_value == "Due Date:  28/06/2026"

    def test_a_long_prefix_is_not_corrected(self) -> None:
        """Defensive cap: a genuine prefix in this domain is 2-3 letters. A
        much longer alphabetic run before a dash is not one, even if it
        happens to contain a zero."""
        page = _page_from_lines([["Invoice", "No.", "SOMETHINGLONG-0123"]])
        field = _identifier_field(page, "invoice_number")
        assert field.normalized_value == "SOMETHINGLONG-0123"

    def test_no_regression_on_english_only_document(self) -> None:
        page = _page_from_lines([["PO", "Number", "P0-2026-9139"]])
        field = _identifier_field(page, "purchase_order_number")
        assert field.normalized_value == "PO-2026-9139"

    def test_no_regression_on_arabic_only_document(self) -> None:
        page = _page_from_lines([["رقم", "الفاتورة", "[NV-2026-522789"]])
        field = _identifier_field(page, "invoice_number")
        assert field.normalized_value == "INV-2026-522789"

    def test_no_regression_on_mixed_document(self) -> None:
        page = _page_from_lines([["Invoice", "No.", "الفاتورة", "[NV-2026-681900"]])
        field = _identifier_field(page, "invoice_number")
        assert field.normalized_value == "INV-2026-681900"


def _date_field(page: OcrPage, name: str) -> ExtractedField[object]:
    return extract_scalar_field(page, LabelIndex.build(page), FieldSpec(name, "date"))


class TestLabelValueTokenFusion:
    """EasyOCR sometimes fuses a label's tail with its own value into one
    token, with no space in between: ``"الاستحقاق : 2026|04|13"``. Measured
    on eval-corpus-v2, `due_date`'s Arabic label continuation and its value
    fuse this way on Arabic-only documents. Whole-string ratio against the
    spelling ``"تاريخ الاستحقاق"`` scores 73.2 - just under the 78 threshold -
    so the label never matched at all, and `due_date` fell back to a
    cross-field false match on `issue_date`'s own label, returning
    *issue_date's value*. See
    reports/evaluation/arabic-failure-taxonomy.md, Category 2.
    """

    def test_fused_label_and_value_resolves_the_real_date(self) -> None:
        page = _page_from_lines([["تاريخ", "الاستحقاق : 2026|04|13"]])
        field = _date_field(page, "due_date")
        assert field.normalized_value == date(2026, 4, 13)

    def test_fused_match_scores_the_full_label(self) -> None:
        page = _page_from_lines([["تاريخ", "الاستحقاق : 2026|04|13"]])
        index = LabelIndex.build(page)
        candidates = index.candidates("due_date")
        assert candidates
        assert candidates[0].score == 100.0
        assert candidates[0].inline_value == "2026|04|13"

    def test_original_ocr_text_is_preserved(self) -> None:
        page = _page_from_lines([["تاريخ", "الاستحقاق : 2026|04|13"]])
        assert page.lines[0].tokens[1].text == "الاستحقاق : 2026|04|13"

    def test_recovered_value_is_noted(self) -> None:
        page = _page_from_lines([["تاريخ", "الاستحقاق : 2026|04|13"]])
        field = _date_field(page, "due_date")
        assert any("recovered from inside the label" in note for note in field.notes)

    def test_bounding_box_is_the_fused_tokens_own_box(self) -> None:
        page = _page_from_lines([["تاريخ", "الاستحقاق : 2026|04|13"]])
        field = _date_field(page, "due_date")
        assert field.bbox == page.lines[0].tokens[1].bbox

    def test_unparseable_recovered_text_falls_through_honestly(self) -> None:
        """When the label recovers but the embedded digits are not a shape
        `parse_date` accepts, the field must report absence, not a guess.

        This is a genuine, separate gap from the fusion this fix targets: the
        digit *groups* inside the token were scrambled by OCR/bidi
        (`"12/2026|15"` for an expected `15/12/2026`), which no amount of
        label-matching can recover. `extract_scalar_field`'s "first candidate
        that actually parses" rule must still hold with an inline value in
        the mix - a match that cannot be parsed is a fallback, never a result.
        """
        page = _page_from_lines([["تاريخ", "الاستحقاق : 12/2026|15"]])
        field = _date_field(page, "due_date")
        assert field.normalized_value is None
        assert any("could not parse a date" in note for note in field.notes)
        assert any("recovered from inside the label" in note for note in field.notes)

    def test_identifiers_never_trigger_this_fallback(self) -> None:
        """No identifier in this domain contains a colon; the anchor cannot
        misfire on one."""
        page = _page_from_lines([["Invoice", "No.", "INV-2026-123456"]])
        index = LabelIndex.build(page)
        match = index.candidates("invoice_number")[0]
        assert match.inline_value is None

    def test_a_bare_value_with_no_label_prefix_does_not_match(self) -> None:
        """The colon anchor is necessary but not sufficient - the label side
        still has to mean something."""
        page = _page_from_lines([["مرحبا", ": 2026|04|13"]])
        index = LabelIndex.build(page)
        assert index.candidates("due_date") == []

    def test_ordinary_unfused_labels_are_unaffected(self) -> None:
        """A clean, already-separate label and value must not be routed
        through the fusion fallback at all."""
        page = _page_from_lines([["Due", "Date", "13/04/2026"]])
        field = _date_field(page, "due_date")
        assert field.normalized_value == date(2026, 4, 13)
        assert not any("recovered from inside the label" in note for note in field.notes)

    def test_english_only_document_is_unaffected(self) -> None:
        page = _page_from_lines([["Due", "Date:", "13/04/2026"]])
        field = _date_field(page, "due_date")
        assert field.normalized_value == date(2026, 4, 13)
