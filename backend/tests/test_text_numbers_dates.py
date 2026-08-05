"""Tests for numeric and date parsing.

Money and dates are where a wrong answer is expensive, so these tables are the
specification rather than an afterthought.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from docsight.schemas.enums import Currency
from docsight.text import (
    detect_currency,
    format_decimal,
    is_amount_token,
    is_date_ambiguous,
    is_rate_annotation,
    looks_numeric,
    parse_date,
    parse_decimal,
    parse_percentage,
    parse_rate_annotation,
    select_amount_text,
)


class TestParseDecimal:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            # plain
            ("450", "450"),
            ("450.00", "450.00"),
            # US/UK grouping
            ("12,450.00", "12450.00"),
            ("1,234,567.89", "1234567.89"),
            # European grouping
            ("12.450,00", "12450.00"),
            ("1.234.567,89", "1234567.89"),
            # space grouping
            ("12 450,00", "12450.00"),
            ("1 234 567.89", "1234567.89"),
            # Arabic-Indic digits and Arabic separators
            ("١٢٬٤٥٠٫٠٠", "12450.00"),
            ("٤٥٠", "450"),
            ("١٢٫٥٠", "12.50"),
            # with currency
            ("AED 12,450.00", "12450.00"),
            ("12,450.00 د.إ", "12450.00"),
            ("$1,234.56", "1234.56"),
            ("SAR 15.75", "15.75"),
            # signs
            ("-1234.56", "-1234.56"),
            ("+1234.56", "1234.56"),
            # accounting negative
            ("(1,234.56)", "-1234.56"),
        ],
    )
    def test_parse(self, raw: str, expected: str) -> None:
        assert parse_decimal(raw) == Decimal(expected)

    @pytest.mark.parametrize("raw", [None, "", "   ", "no digits here", "abc", "---"])
    def test_returns_none_not_zero(self, raw: str | None) -> None:
        """Absent must never become 0.

        A missing total silently reported as 0.00 would pass arithmetic checks
        and look like a successful extraction.
        """
        assert parse_decimal(raw) is None

    def test_ambiguous_three_digit_group_resolves_to_thousands(self) -> None:
        """'1.500' is 1500 (grouped), not 1.5.

        Documented, bounded limitation: invoice amounts are far more often
        thousands-grouped than given to three decimal places.
        """
        assert parse_decimal("1.500") == Decimal("1500")
        assert parse_decimal("1,500") == Decimal("1500")

    def test_two_digit_group_resolves_to_decimal(self) -> None:
        assert parse_decimal("12,45") == Decimal("12.45")
        assert parse_decimal("0,50") == Decimal("0.50")

    def test_last_separator_wins_when_both_present(self) -> None:
        assert parse_decimal("12,450.75") == Decimal("12450.75")
        assert parse_decimal("12.450,75") == Decimal("12450.75")

    def test_no_float_precision_loss(self) -> None:
        """0.07 is not representable as a binary float; Decimal must be exact."""
        assert parse_decimal("12450.07") == Decimal("12450.07")
        assert parse_decimal("0.1") + parse_decimal("0.2") == Decimal("0.3")  # type: ignore[operator]

    def test_dropped_digit_produces_a_different_value(self) -> None:
        """The observed '٤٥٠' -> '٤٥' OCR error must remain detectable."""
        assert parse_decimal("٤٥٠") == Decimal("450")
        assert parse_decimal("٤٥") == Decimal("45")


class TestParsePercentage:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("5%", "5"),
            ("VAT (5%)", "5"),
            ("15%", "15"),
            ("ضريبة القيمة المضافة ٥٪", "5"),
            ("12.5%", "12.5"),
        ],
    )
    def test_parse(self, raw: str, expected: str) -> None:
        assert parse_percentage(raw) == Decimal(expected)

    def test_no_percent_sign_returns_none(self) -> None:
        assert parse_percentage("VAT 5") is None
        assert parse_percentage(None) is None


class TestDetectCurrency:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("AED 12,450.00", Currency.AED),
            ("12,450.00 د.إ", Currency.AED),
            ("١٢٬٤٥٠ درهم", Currency.AED),
            ("SAR 500", Currency.SAR),
            ("500 ر.س", Currency.SAR),
            ("٥٠٠ ريال", Currency.SAR),
            ("USD 100", Currency.USD),
            ("$100", Currency.USD),
            ("100 دولار", Currency.USD),
        ],
    )
    def test_detect(self, raw: str, expected: Currency) -> None:
        assert detect_currency(raw) == expected

    def test_rial_sign_ligature(self) -> None:
        """NFKC folds U+FDFC (﷼) to 'ريال', so the ligature is covered."""
        assert detect_currency("٥٠٠ ﷼") == Currency.SAR

    def test_unknown_returns_none_not_a_default(self) -> None:
        """Guessing a default currency would silently mislabel every amount."""
        assert detect_currency("12,450.00") is None


class TestLooksNumeric:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("12,450.00", True),
            ("٤٥٠", True),
            ("3", True),
            ("AED 450", True),
            ("Consulting services", False),
            ("خدمات استشارية", False),
            ("", False),
        ],
    )
    def test_looks_numeric(self, raw: str, expected: bool) -> None:
        assert looks_numeric(raw) is expected


class TestFormatDecimal:
    def test_two_places(self) -> None:
        assert format_decimal(Decimal("12450")) == "12450.00"

    def test_rounds(self) -> None:
        assert format_decimal(Decimal("12450.567")) == "12450.57"


class TestParseDate:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            # ISO, unambiguous
            ("2026-08-04", date(2026, 8, 4)),
            ("2026/08/04", date(2026, 8, 4)),
            # day-first numeric (MENA convention)
            ("04/08/2026", date(2026, 8, 4)),
            ("04-08-2026", date(2026, 8, 4)),
            ("04.08.2026", date(2026, 8, 4)),
            # forced by an out-of-range component
            ("25/03/2026", date(2026, 3, 25)),
            ("2026-12-31", date(2026, 12, 31)),
            # two-digit year
            ("04/08/26", date(2026, 8, 4)),
            # Arabic-Indic digits
            ("٠٤/٠٨/٢٠٢٦", date(2026, 8, 4)),
            ("٢٠٢٦-٠٨-٠٤", date(2026, 8, 4)),
            # English month names
            ("4 August 2026", date(2026, 8, 4)),
            ("4 Aug 2026", date(2026, 8, 4)),
            ("August 4, 2026", date(2026, 8, 4)),
            ("Sept 9 2026", date(2026, 9, 9)),
            # Arabic month names - Gulf/Egyptian
            ("٤ أغسطس ٢٠٢٦", date(2026, 8, 4)),
            ("15 يناير 2026", date(2026, 1, 15)),
            ("1 ديسمبر 2026", date(2026, 12, 1)),
            # Arabic month names - Levantine
            ("15 كانون الثاني 2026", date(2026, 1, 15)),
            ("3 تشرين الأول 2026", date(2026, 10, 3)),
        ],
    )
    def test_parse(self, raw: str, expected: date) -> None:
        assert parse_date(raw) == expected

    def test_embedded_in_a_label(self) -> None:
        assert parse_date("Issue Date: 04/08/2026") == date(2026, 8, 4)
        assert parse_date("تاريخ الإصدار: ٠٤/٠٨/٢٠٢٦") == date(2026, 8, 4)

    def test_day_first_is_the_default(self) -> None:
        """DD/MM is the dominant convention in the target region."""
        assert parse_date("03/04/2026") == date(2026, 4, 3)

    def test_month_first_when_requested(self) -> None:
        assert parse_date("03/04/2026", day_first=False) == date(2026, 3, 4)

    def test_out_of_range_component_overrides_the_preference(self) -> None:
        """25 cannot be a month, so day_first is irrelevant here."""
        assert parse_date("25/03/2026", day_first=False) == date(2026, 3, 25)

    @pytest.mark.parametrize(
        "raw",
        [None, "", "no date here", "32/13/2026", "2026-13-45", "abc/def/ghi"],
    )
    def test_unparseable_returns_none(self, raw: str | None) -> None:
        """A wrong-but-plausible date is worse than no date."""
        assert parse_date(raw) is None

    def test_invalid_day_for_month_rejected(self) -> None:
        assert parse_date("31/02/2026") is None


class TestDateAmbiguity:
    @pytest.mark.parametrize("raw", ["03/04/2026", "01/02/2026", "05-06-2026"])
    def test_ambiguous_flagged(self, raw: str) -> None:
        """An ambiguous date is a legitimate reason to ask a human."""
        assert is_date_ambiguous(raw) is True

    @pytest.mark.parametrize(
        "raw", ["25/03/2026", "2026-08-04", "4 August 2026", "13/04/2026", None, ""]
    )
    def test_unambiguous_not_flagged(self, raw: str | None) -> None:
        assert is_date_ambiguous(raw) is False

    def test_identical_components_not_ambiguous(self) -> None:
        """03/03/2026 reads the same either way."""
        assert is_date_ambiguous("03/03/2026") is False


class TestOcrPlausibleDateSeparators:
    """EasyOCR reads the ``/`` of a rendered date as ``|``.

    Every string in the accepted table below was produced by the real provider
    on the evaluation corpus and is recorded in
    ``reports/evaluation/failures.json``. Before this was handled they were 67
    unparseable dates and an ``issue_date`` accuracy of 5.6%.
    """

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            # Measured OCR output, verbatim.
            ("14/05|2026", date(2026, 5, 14)),
            ("22|02/2026", date(2026, 2, 22)),
            ("26|11|2026", date(2026, 11, 26)),
            ("28/06|/2026", date(2026, 6, 28)),
            ("08/01//|2026", date(2026, 1, 8)),
            # Backslash, the other stroke this engine confuses.
            ("04\\08\\2026", date(2026, 8, 4)),
            # ISO form, same tolerance.
            ("2026|08|04", date(2026, 8, 4)),
            # Arabic-Indic digits with a mangled separator.
            ("٠٤|٠٨|٢٠٢٦", date(2026, 8, 4)),
            ("٢٠٢٦|٠٨|٠٤", date(2026, 8, 4)),
            # Still found when embedded in a label.
            ("Issue Date: 14/05|2026", date(2026, 5, 14)),
            ("تاريخ الإصدار: ٠٤|٠٨|٢٠٢٦", date(2026, 8, 4)),
        ],
    )
    def test_pipe_accepted_between_numeric_components(self, raw: str, expected: date) -> None:
        assert parse_date(raw) == expected

    @pytest.mark.parametrize(
        "raw",
        [
            # Validation is unchanged: a tolerated separator does not buy a
            # date that is not a date.
            "32|13|2026",
            "31|02|2026",
            "00|00|2026",
            # A separator run long enough to be a table rule, not a date.
            "04||||08||||2026",
            # Whitespace around the separator means two numbers in adjacent
            # table cells, not a date.
            "10 | 130 | 2026",
        ],
    )
    def test_still_rejected(self, raw: str) -> None:
        assert parse_date(raw) is None

    def test_pipe_is_not_replaced_globally(self) -> None:
        """The tolerance is scoped to numeric components only.

        A pipe between month *names* stays a pipe, so a table header is never
        reinterpreted as a date.
        """
        assert parse_date("4|August|2026") is None
        assert parse_date("Qty | Unit Price | Amount") is None

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [("04-08|2026", date(2026, 8, 4)), ("04.08|2026", date(2026, 8, 4))],
    )
    def test_mixed_separators_accepted(self, raw: str, expected: date) -> None:
        assert parse_date(raw) == expected

    def test_ambiguity_still_detected_through_a_mangled_separator(self) -> None:
        """A date the reviewer should be asked about stays flagged."""
        assert is_date_ambiguous("05|06|2026") is True
        assert is_date_ambiguous("25|03|2026") is False


class TestRateAnnotation:
    """``(5%)`` on a VAT line is a rate, never the amount."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("5%", "5"),
            ("(5%)", "5"),
            ("15%", "15"),
            ("(15%)", "15"),
            ("[15%]", "15"),
            ("15 %", "15"),
            ("%5", "5"),
            ("12.5%", "12.5"),
            # Arabic percent sign and Arabic-Indic digits.
            ("٥٪", "5"),
            ("(١٥٪)", "15"),
        ],
    )
    def test_parsed(self, raw: str, expected: str) -> None:
        assert parse_rate_annotation(raw) == Decimal(expected)
        assert is_rate_annotation(raw) is True

    @pytest.mark.parametrize(
        "raw",
        [
            None,
            "",
            # Contains a rate but is not only a rate - dropping this token
            # would drop the label with it.
            "VAT (5%)",
            "5% discount",
            # Amounts must never be mistaken for rates.
            "8,217.18",
            "0.00",
            "SAR",
        ],
    )
    def test_not_a_rate(self, raw: str | None) -> None:
        assert parse_rate_annotation(raw) is None
        assert is_rate_annotation(raw) is False


class TestSelectAmountText:
    """EasyOCR fuses a misread currency word into the amount's own token."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            # Measured single-token output from the real provider.
            ("$4R 145,503. 00", "145,503. 00"),
            ("$4R 69.248.50", "69.248.50"),
            ("$4R 10,387.28", "10,387.28"),
            ("$AR 21,825.45", "21,825.45"),
            # Clean input is unaffected.
            ("AED 32,137.50", "32,137.50"),
            ("8,217.18", "8,217.18"),
            ("0.00", "0.00"),
            # A rate fused into the same token loses to the amount on digits.
            ("VAT 5% 8,217.18", "8,217.18"),
        ],
    )
    def test_amount_substring_wins_over_debris(self, raw: str, expected: str) -> None:
        assert select_amount_text(raw) == expected

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("$4R 145,503. 00", "145503.00"),
            ("$4R 10,387.28", "10387.28"),
            ("$AR 21,825.45", "21825.45"),
            ("AED 32,137.50", "32137.50"),
            ("VAT 5% 8,217.18", "8217.18"),
        ],
    )
    def test_selected_substring_parses_to_the_amount(self, raw: str, expected: str) -> None:
        assert parse_decimal(select_amount_text(raw)) == Decimal(expected)

    def test_known_limitation_repeated_dot_separator(self) -> None:
        """A comma OCRed as a dot is still misread, and that is not this
        function's doing.

        `select_amount_text` picks the right substring; `parse_decimal` then
        applies its documented rule that a repeated separator is thousands
        grouping, which turns `69.248.50` into 6,924,850. Pinned here so the
        limitation is visible and a future change to the separator rule shows up
        as a failing test rather than a silent metric shift.
        """
        assert select_amount_text("$4R 69.248.50") == "69.248.50"
        assert parse_decimal("69.248.50") == Decimal("6924850")

    def test_accounting_negative_is_not_sliced_apart(self) -> None:
        """Slicing the brackets off would flip a credit note's sign."""
        assert parse_decimal(select_amount_text("(1,234.56)")) == Decimal("-1234.56")

    def test_leading_minus_survives(self) -> None:
        assert parse_decimal(select_amount_text("SAR -1,234.56")) == Decimal("-1234.56")

    @pytest.mark.parametrize("raw", [None, "", "no digits at all"])
    def test_no_number_returns_none(self, raw: str | None) -> None:
        assert select_amount_text(raw) is None


class TestAmountToken:
    @pytest.mark.parametrize(
        "raw", ["8,217.18", "0.00", "145,503.", "1234", "١٢٬٤٥٠٫٠٠", "-1234.56"]
    )
    def test_is_an_amount(self, raw: str) -> None:
        assert is_amount_token(raw) is True

    @pytest.mark.parametrize(
        "raw",
        [
            None,
            "",
            "AED",
            # EasyOCR's read of "SAR". Its stray 4 is the first number in the
            # value region and became the extracted amount before this existed.
            "$4R",
            "(5%)",
            "المضافة",
        ],
    )
    def test_is_not_an_amount(self, raw: str | None) -> None:
        assert is_amount_token(raw) is False
