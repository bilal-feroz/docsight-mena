"""Tests for the synthetic invoice generator.

Ground truth produced here is the foundation for every downstream metric, so
these assertions are deliberately strict: if a box is wrong, the evaluation
harness will happily report confident nonsense.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest
from PIL import ImageFont

from docsight.schemas.enums import Currency, Language, TextDirection
from docsight.text import normalize_text
from synthetic.content import VAT_RATES, generate_content
from synthetic.fonts import DEV_FONTS, FontsMissingError, fonts_dir, require_fonts
from synthetic.generate import generate_corpus, generate_document, write_document
from synthetic.shaping import layout_words, segment_runs

ALL_LANGUAGES = [Language.EN, Language.AR, Language.MIXED]


@pytest.fixture(scope="session", autouse=True)
def _require_fonts() -> None:
    try:
        require_fonts(DEV_FONTS)
    except FontsMissingError as exc:
        pytest.skip(str(exc))


class TestBidiSegmentation:
    """Correct handling of mixed-direction lines.

    A naive layout places every word in paragraph direction, which renders
    "TAX INVOICE" inside an Arabic line as "INVOICE TAX" — each word right, the
    phrase wrong.
    """

    def test_pure_arabic_is_one_rtl_run(self) -> None:
        runs = segment_runs(["فاتورة", "ضريبية"], TextDirection.RTL)
        assert runs == [(TextDirection.RTL, ["فاتورة", "ضريبية"])]

    def test_pure_latin_is_one_ltr_run(self) -> None:
        runs = segment_runs(["TAX", "INVOICE"], TextDirection.LTR)
        assert runs == [(TextDirection.LTR, ["TAX", "INVOICE"])]

    def test_bilingual_label_splits_into_two_runs(self) -> None:
        runs = segment_runs(["TAX", "INVOICE", "/", "فاتورة", "ضريبية"], TextDirection.RTL)
        assert [direction for direction, _ in runs] == [
            TextDirection.LTR,
            TextDirection.RTL,
        ]
        assert runs[0][1] == ["TAX", "INVOICE", "/"]

    def test_neutral_words_attach_to_the_run_in_progress(self) -> None:
        runs = segment_runs(["PO-2026-5168"], TextDirection.RTL)
        assert len(runs) == 1

    def test_latin_phrase_inside_rtl_paragraph_reads_left_to_right(self) -> None:
        """The defining assertion for embedded runs."""
        font = ImageFont.truetype(str(fonts_dir() / "NotoNaskhArabic-Regular.ttf"), 24)
        placed = layout_words(
            ["TAX", "INVOICE", "/", "فاتورة"],
            font,
            anchor_x=900,
            top_y=20,
            direction=TextDirection.RTL,
        )
        by_text = {word.text: word for word in placed}
        # Within the embedded Latin run, TAX precedes INVOICE visually - this is
        # the property a naive RTL layout gets wrong.
        assert by_text["TAX"].x0 < by_text["INVOICE"].x0
        # The runs themselves are ordered right-to-left: the Latin run comes
        # first logically, so it sits rightmost and the Arabic falls to its left.
        assert by_text["فاتورة"].x1 < by_text["TAX"].x0

    def test_results_stay_in_logical_order(self) -> None:
        """Ground truth maps back onto the input regardless of placement."""
        font = ImageFont.truetype(str(fonts_dir() / "NotoNaskhArabic-Regular.ttf"), 24)
        words = ["TAX", "INVOICE", "/", "فاتورة", "ضريبية"]
        placed = layout_words(words, font, anchor_x=900, top_y=20, direction=TextDirection.RTL)
        assert [word.text for word in placed] == words


class TestContent:
    @pytest.mark.parametrize("currency", list(Currency))
    def test_arithmetic_reconciles_exactly(self, currency: Currency) -> None:
        """Without exact reconciliation the pipeline's arithmetic check is
        untestable — every document would look inconsistent."""
        content = generate_content(7, currency=currency)
        assert sum(item.total for item in content.line_items) == content.subtotal
        assert content.subtotal + content.vat_amount == content.total_amount

    @pytest.mark.parametrize("currency", list(Currency))
    def test_vat_matches_the_jurisdiction_rate(self, currency: Currency) -> None:
        content = generate_content(11, currency=currency)
        expected = (content.subtotal * VAT_RATES[currency] / 100).quantize(Decimal("0.01"))
        assert content.vat_amount == expected

    def test_deterministic_for_a_seed(self) -> None:
        assert generate_content(99) == generate_content(99)

    def test_different_seeds_differ(self) -> None:
        assert generate_content(1).invoice_number != generate_content(2).invoice_number

    def test_trn_is_fifteen_digits(self) -> None:
        content = generate_content(5, currency=Currency.AED)
        assert len(content.vendor_trn) == 15
        assert content.vendor_trn.isdigit()

    def test_saudi_vat_number_convention(self) -> None:
        content = generate_content(5, currency=Currency.SAR)
        assert content.vendor_trn.startswith("3")
        assert content.vendor_trn.endswith("3")

    def test_due_date_follows_issue_date(self) -> None:
        content = generate_content(13)
        assert content.due_date > content.issue_date


class TestDeterminism:
    def test_same_seed_produces_identical_pixels(self, tmp_path: Path) -> None:
        """Byte-identical regeneration is what makes the corpus reproducible
        without committing it."""
        first = generate_document(42, language=Language.AR)
        second = generate_document(42, language=Language.AR)

        path_a, _ = write_document(first, tmp_path / "a")
        path_b, _ = write_document(second, tmp_path / "b")

        digest_a = hashlib.sha256(path_a.read_bytes()).hexdigest()
        digest_b = hashlib.sha256(path_b.read_bytes()).hexdigest()
        assert digest_a == digest_b

    def test_same_seed_produces_identical_ground_truth(self) -> None:
        first = generate_document(42, language=Language.MIXED)
        second = generate_document(42, language=Language.MIXED)
        assert first.ground_truth_payload() == second.ground_truth_payload()

    def test_different_seeds_produce_different_pixels(self, tmp_path: Path) -> None:
        path_a, _ = write_document(generate_document(1, language=Language.EN), tmp_path / "a")
        path_b, _ = write_document(generate_document(2, language=Language.EN), tmp_path / "b")
        assert (
            hashlib.sha256(path_a.read_bytes()).hexdigest()
            != hashlib.sha256(path_b.read_bytes()).hexdigest()
        )


class TestGroundTruth:
    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_page_size_is_a4_at_150dpi(self, language: Language) -> None:
        document = generate_document(21, language=language)
        assert document.image.size == (1240, 1754)

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_required_fields_are_present_with_evidence(self, language: Language) -> None:
        document = generate_document(21, language=language)
        truth = document.ground_truth
        for name in (
            "invoice_number",
            "issue_date",
            "due_date",
            "purchase_order_number",
            "vendor_name",
            "vendor_tax_registration_number",
            "customer_name",
            "subtotal",
            "vat_amount",
            "total_amount",
            "payment_terms",
        ):
            field = getattr(truth, name)
            assert field.is_present, f"{name} missing for {language}"
            assert field.has_evidence, f"{name} has no bounding box for {language}"

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_every_box_lies_within_the_page(self, language: Language) -> None:
        """Box validity should be exactly 1.0; anything less is a frame bug."""
        document = generate_document(33, language=language)
        width, height = document.image.size
        for name, field in document.ground_truth.scalar_fields().items():
            if field.bbox is None:
                continue
            assert field.bbox.x1 <= width, f"{name} overflows page width"
            assert field.bbox.y1 <= height, f"{name} overflows page height"
            assert field.bbox.x0 >= 0, f"{name} has negative x0"
            assert field.bbox.y0 >= 0, f"{name} has negative y0"

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_line_items_have_boxes_for_every_cell(self, language: Language) -> None:
        document = generate_document(33, language=language)
        assert document.ground_truth.line_items
        for item in document.ground_truth.line_items:
            for key, field in item.fields.items():
                assert field.has_evidence, f"row {item.row_index} cell {key} has no box"

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_ground_truth_arithmetic_is_consistent(self, language: Language) -> None:
        truth = generate_document(33, language=language).ground_truth
        assert truth.arithmetic_is_consistent is True
        assert truth.line_items_reconcile is True

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_extraction_confidence_is_perfect(self, language: Language) -> None:
        """Ground truth is by definition certain."""
        assert generate_document(33, language=language).ground_truth.extraction_confidence == 1.0


class TestTokenLayer:
    """The token layer is what the oracle OCR provider replays."""

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_tokens_are_produced(self, language: Language) -> None:
        document = generate_document(42, language=language)
        assert len(document.tokens) > 30

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_tokens_are_logical_order_standard_unicode(self, language: Language) -> None:
        """No Presentation Forms may leak into ground truth."""
        document = generate_document(42, language=language)
        for token in document.tokens:
            assert not any(0xFB50 <= ord(char) <= 0xFEFF for char in token.text), (
                f"shaped glyphs leaked into token text: {token.text!r}"
            )
            assert token.text == normalize_text(token.text) or token.normalized_text

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_token_boxes_contain_ink(self, language: Language) -> None:
        """The load-bearing assertion: every recorded box has pixels in it."""
        document = generate_document(42, language=language)
        pixels = np.array(document.image.convert("L"))
        for token in document.tokens:
            box = token.bbox
            crop = pixels[int(box.y0) : int(box.y1) + 1, int(box.x0) : int(box.x1) + 1]
            assert crop.size > 0, f"empty crop for {token.text!r}"
            assert float((crop < 128).mean()) > 0.005, f"no ink in box for {token.text!r}"

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_invoice_number_appears_in_the_token_layer(self, language: Language) -> None:
        document = generate_document(42, language=language)
        expected = document.ground_truth.invoice_number.value
        assert expected is not None
        assert any(expected in token.text for token in document.tokens)

    def test_confidence_is_one_because_this_is_truth(self) -> None:
        document = generate_document(42, language=Language.EN)
        assert all(token.confidence == 1.0 for token in document.tokens)


class TestCorpus:
    def test_generates_balanced_languages(self, tmp_path: Path) -> None:
        """Cycling rather than sampling keeps per-language sample sizes equal."""
        generate_corpus(seed=100, count=6, out_dir=tmp_path)
        languages = [
            json.loads(path.read_text(encoding="utf-8"))["language"]
            for path in sorted(tmp_path.glob("*.json"))
        ]
        assert sorted(languages) == ["ar", "ar", "en", "en", "mixed", "mixed"]

    def test_writes_image_and_ground_truth_pairs(self, tmp_path: Path) -> None:
        generate_corpus(seed=200, count=3, out_dir=tmp_path)
        assert len(list(tmp_path.glob("*.png"))) == 3
        assert len(list(tmp_path.glob("*.json"))) == 3

    def test_ground_truth_json_is_utf8_and_readable(self, tmp_path: Path) -> None:
        generate_corpus(seed=300, count=1, out_dir=tmp_path)
        payload = json.loads(next(tmp_path.glob("*.json")).read_text(encoding="utf-8"))
        assert payload["schema_version"] == "1.0"
        assert payload["page_size"] == [1240, 1754]
        assert payload["tokens"]
        assert payload["fields"]["invoice_number"]["value"].startswith("INV-")
