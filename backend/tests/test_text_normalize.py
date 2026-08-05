"""Tests for Arabic/English normalization and script detection."""

from __future__ import annotations

import pytest

from docsight.schemas.enums import Language, Script
from docsight.text import (
    detect_language,
    detect_script,
    fold_digits,
    fold_presentation_forms,
    normalize_for_matching,
    normalize_text,
    split_by_script,
    strip_diacritics,
    strip_invisible,
    strip_tatweel,
)


class TestDigitFolding:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("٠١٢٣٤٥٦٧٨٩", "0123456789"),  # Arabic-Indic
            ("۰۱۲۳۴۵۶۷۸۹", "0123456789"),  # Extended Arabic-Indic / Persian
            ("٤٥٠", "450"),
            ("١٢٤٥٠", "12450"),
            ("450", "450"),
            ("INV-٢٠٢٦-٠٠٠٤١٧", "INV-2026-000417"),
        ],
    )
    def test_fold(self, raw: str, expected: str) -> None:
        assert fold_digits(raw) == expected

    def test_dropped_digit_is_a_different_value(self) -> None:
        """Regression guard for the error observed during probing.

        EasyOCR read '٤٥٠ درهم' as '٤٥ درهم'. Normalization must not paper over
        that - 450 and 45 must stay distinct so evaluation counts it as wrong.
        """
        assert normalize_text("٤٥٠") != normalize_text("٤٥")
        assert normalize_text("٤٥٠") == "450"


class TestPresentationForms:
    def test_shaped_arabic_folds_to_standard_unicode(self) -> None:
        """The generator renders presentation forms; ground truth is standard.

        Without this fold every Arabic string would compare unequal to its own
        ground truth. See ADR-0006.
        """
        shaped = "ﻑﺎﺘﻮﺮﺓ"  # shaped 'فاتورة'
        assert fold_presentation_forms(shaped) == "فاتورة"

    def test_lam_alef_ligature_decomposes(self) -> None:
        """U+FEFB is one codepoint that must become two.

        This is why character offsets cannot be derived from a shaped string,
        and why ground truth is always built from the logical string.
        """
        assert fold_presentation_forms("ﻻ") == "لا"
        assert len(fold_presentation_forms("ﻻ")) == 2

    def test_normalize_text_applies_the_fold(self) -> None:
        assert normalize_text("ﻑﺎﺘﻮﺮﺓ") == "فاتورة"


class TestPersoArabicFolding:
    """Encoding variants of Arabic letters, unified by the conservative pass.

    These fold in ``normalize_text`` rather than only in matching because NFKC
    itself emits them, so without the fold normalization is not idempotent.
    """

    @pytest.mark.parametrize(
        ("variant", "canonical"),
        [
            ("ی", "ي"),  # U+06CC farsi yeh -> U+064A arabic yeh
            ("ک", "ك"),  # U+06A9 keheh     -> U+0643 arabic kaf
            ("ھ", "ه"),  # U+06BE heh doachashmee -> U+0647 heh
        ],
    )
    def test_variants_fold(self, variant: str, canonical: str) -> None:
        assert normalize_text(variant) == canonical

    def test_rial_ligature_matches_plain_spelling(self) -> None:
        """NFKC(U+FDFC) is 'ریال' with FARSI YEH, not 'ريال' with ARABIC YEH.

        Verified against unicodedata, not assumed. Without the Perso-Arabic fold
        the rial sign would never match the spelled-out currency name.
        """
        assert normalize_text("﷼") == normalize_text("ريال")

    def test_normalization_is_idempotent(self) -> None:
        """normalize(normalize(x)) == normalize(x) for every sample.

        Idempotence is what lets normalization be applied at several pipeline
        stages without changing the result.
        """
        samples = [
            "﷼",
            "ﻑﺎﺘﻮﺮﺓ",
            "١٢٬٤٥٠٫٠٠",
            "فاتـــورة ضريبية",
            "‏المجموع الكلي‎",
            "TAX INVOICE",
            "ﻻ",
        ]
        for sample in samples:
            once = normalize_text(sample)
            assert normalize_text(once) == once, f"not idempotent: {sample!r}"


class TestInvisibleCharacters:
    @pytest.mark.parametrize(
        "invisible",
        ["‎", "‏", "‪", "‬", "⁦", "⁩", "﻿", "​"],
    )
    def test_bidi_and_zero_width_removed(self, invisible: str) -> None:
        """These survive OCR and copy-paste and break equality invisibly."""
        assert strip_invisible(f"AED{invisible}450") == "AED450"

    def test_normalize_removes_them(self) -> None:
        assert normalize_text("‏المجموع‎") == "المجموع"


class TestNumericPunctuation:
    def test_arabic_decimal_separator_becomes_period(self) -> None:
        """U+066B looks like a comma but means a decimal point.

        Mapping it to ',' would turn 12٫5 into 125 - a 10x error in a total.
        """
        assert normalize_text("12٫50") == "12.50"

    def test_arabic_thousands_separator_becomes_comma(self) -> None:
        assert normalize_text("12٬450") == "12,450"

    def test_combined_arabic_amount(self) -> None:
        assert normalize_text("١٢٬٤٥٠٫٠٠") == "12,450.00"

    def test_arabic_percent_sign(self) -> None:
        assert normalize_text("٥٪") == "5%"


class TestConservativeNormalization:
    def test_tatweel_removed(self) -> None:
        assert strip_tatweel("فاتـــورة") == "فاتورة"

    def test_diacritics_preserved_by_normalize_text(self) -> None:
        """Diacritics carry meaning; stripping them here would inflate CER."""
        assert "َ" in normalize_text("فَاتورة")

    def test_letter_variants_preserved_by_normalize_text(self) -> None:
        assert normalize_text("أحمد") == "أحمد"

    def test_whitespace_collapsed(self) -> None:
        assert normalize_text("  Invoice   No  ") == "Invoice No"

    def test_empty_input(self) -> None:
        assert normalize_text("") == ""


class TestMatchingNormalization:
    def test_diacritics_stripped(self) -> None:
        assert strip_diacritics("الرَّقْم") == "الرقم"

    @pytest.mark.parametrize(
        ("variant", "canonical"),
        [
            ("أحمد", "احمد"),
            ("إبراهيم", "ابراهيم"),
            ("آخر", "اخر"),
            ("مصطفى", "مصطفي"),
            ("فاتورة", "فاتوره"),
        ],
    )
    def test_letter_variants_unified(self, variant: str, canonical: str) -> None:
        """OCR confuses these constantly; a label lookup must not fail on them."""
        assert normalize_for_matching(variant) == normalize_for_matching(canonical)

    def test_label_variants_collapse_to_one_key(self) -> None:
        forms = ["الرقم الضريبي", "الرَّقم الضريبى", "الرقم  الضريبي:", "الرقم الضريبي ـ"]
        keys = {normalize_for_matching(form) for form in forms}
        assert len(keys) == 1

    def test_case_folded(self) -> None:
        assert normalize_for_matching("Invoice No.") == normalize_for_matching("INVOICE NO")

    def test_punctuation_dropped(self) -> None:
        assert normalize_for_matching("Invoice #:") == "invoice"

    def test_keep_digits_false_removes_numbers(self) -> None:
        assert normalize_for_matching("VAT 5%", keep_digits=False) == "vat"


class TestScriptDetection:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("فاتورة", Script.ARAB),
            ("INVOICE", Script.LATN),
            ("12450", Script.DIGIT),
            ("٤٥٠", Script.DIGIT),
            ("Invoice فاتورة", Script.MIXED),
            ("---", Script.OTHER),
            ("", Script.OTHER),
        ],
    )
    def test_detect(self, text: str, expected: Script) -> None:
        assert detect_script(text) == expected

    def test_digits_are_neutral_not_mixing(self) -> None:
        """Without this rule nearly every invoice token would read as MIXED.

        '٤٥٠ درهم' is Arabic; 'AED 450' is Latin. Only Arabic letters together
        with Latin letters make a token genuinely mixed.
        """
        assert detect_script("٤٥٠ درهم") == Script.ARAB
        assert detect_script("AED 450") == Script.LATN
        assert detect_script("450 درهم AED") == Script.MIXED


class TestSplitByScript:
    """The recovery mechanism for a fused bilingual OCR token.

    EasyOCR returns the bilingual customer-block label as one token —
    ``"Bill To فاتورة إلى"`` — on every mixed-language document, verified via
    the real pipeline. Splitting it at the script boundary is what lets label
    matching recover both real spellings instead of failing on the fused
    whole (docs/... arabic-failure-taxonomy.md, Category 1).
    """

    def test_splits_at_the_script_boundary(self) -> None:
        assert split_by_script("Bill To فاتورة إلى") == ["Bill To", "فاتورة إلى"]

    def test_arabic_then_latin(self) -> None:
        assert split_by_script("فاتورة إلى Bill To") == ["فاتورة إلى", "Bill To"]

    def test_digits_attach_to_the_open_run_not_split_off(self) -> None:
        """A trailing amount fused onto a Latin label stays with that run.

        This is what keeps a genuine multi-word window like
        ``"Subtotal المجموع الفرعي AED 164,343.50"`` from being torn into three
        pieces when it legitimately needs only the Arabic/Latin boundary
        respected — the digits are not their own script.
        """
        assert split_by_script("AED 164,343.50") == ["AED 164,343.50"]

    def test_single_script_is_not_split(self) -> None:
        assert split_by_script("فاتورة ضريبية") == ["فاتورة ضريبية"]
        assert split_by_script("TAX INVOICE") == ["TAX INVOICE"]

    def test_identifier_is_not_split(self) -> None:
        """Digits and dashes are script-neutral; a bare identifier is one run."""
        assert split_by_script("INV-2026-123456") == ["INV-2026-123456"]
        assert split_by_script("PO-2026-1433") == ["PO-2026-1433"]

    def test_three_way_mix(self) -> None:
        assert split_by_script("TAX INVOICE فاتورة ضريبية Total") == [
            "TAX INVOICE",
            "فاتورة ضريبية",
            "Total",
        ]

    def test_leading_neutral_characters_are_dropped(self) -> None:
        assert split_by_script(" : 123") == []
        assert split_by_script("") == []

    def test_pure_punctuation_and_digits_yield_no_runs(self) -> None:
        assert split_by_script("12,450.00") == []
        assert split_by_script("---") == []

    def test_does_not_mutate_input(self) -> None:
        text = "Bill To فاتورة إلى"
        original = str(text)
        split_by_script(text)
        assert text == original


class TestLanguageDetection:
    def test_arabic_document(self) -> None:
        tokens = ["فاتورة", "ضريبية", "المجموع", "الكلي", "التاريخ"]
        assert detect_language(tokens) == Language.AR

    def test_english_document(self) -> None:
        tokens = ["TAX", "INVOICE", "Total", "Date", "Vendor"]
        assert detect_language(tokens) == Language.EN

    def test_mixed_document(self) -> None:
        tokens = ["TAX", "INVOICE", "Total", "فاتورة", "المجموع", "التاريخ"]
        assert detect_language(tokens) == Language.MIXED

    def test_single_stray_token_does_not_flip_classification(self) -> None:
        """One English word on an Arabic invoice must not reclassify it.

        Evaluation reports per language, so a misclassified document lands in
        the wrong bucket and quietly distorts both.
        """
        tokens = ["فاتورة", "ضريبية", "المجموع", "الكلي", "التاريخ", "الرقم", "TOTAL"]
        assert detect_language(tokens) == Language.AR

    def test_genuine_bilingual_is_mixed(self) -> None:
        tokens = ["فاتورة", "ضريبية", "المجموع", "TAX", "INVOICE", "TOTAL"]
        assert detect_language(tokens) == Language.MIXED

    def test_digits_only_defaults_to_english(self) -> None:
        assert detect_language(["123", "456"]) == Language.EN

    def test_empty(self) -> None:
        assert detect_language([]) == Language.EN
