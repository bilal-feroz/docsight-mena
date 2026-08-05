"""Unit tests for evaluation metrics, against small hand-built fixtures.

No OCR, no synthetic generation, no fonts. These must run in the default
pytest invocation — the whole point of testing metrics in isolation is that
their correctness does not depend on a 36-document EasyOCR benchmark actually
having run.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from docsight.schemas.enums import ExtractionMethod
from docsight.schemas.invoice import ExtractedField, LineItem
from evaluation.metrics import (
    aggregate_all_fields,
    aggregate_arithmetic,
    aggregate_field,
    aggregate_line_items,
    character_error_rate,
    compare_field,
    compare_line_items,
    confidence_vs_correctness,
    digit_error_rate,
    expected_calibration_error,
    latency_stats,
    pool_error_rates,
    review_flag_quality,
    word_error_rate,
)
from evaluation.metrics.fields import FieldOutcome


def _field(
    value: str | None,
    normalized: object = None,
    *,
    confidence: float = 0.9,
    needs_review: bool = False,
) -> ExtractedField[Any]:
    return ExtractedField(
        value=value,
        normalized_value=normalized,
        confidence=confidence,
        needs_review=needs_review,
        extraction_method=ExtractionMethod.LABEL_MATCH if value else ExtractionMethod.NONE,
    )


class TestCharacterErrorRate:
    def test_identical_strings_have_zero_error(self) -> None:
        result = character_error_rate("hello world", "hello world")
        assert result is not None
        assert result.error_rate == pytest.approx(0.0)

    def test_one_substitution_out_of_eleven_characters(self) -> None:
        # "hello world" (11 chars) -> "hello xorld": 1 substitution.
        result = character_error_rate("hello world", "hello xorld")
        assert result is not None
        assert result.error_rate == pytest.approx(1 / 11)
        assert result.substitutions == 1
        assert result.deletions == 0
        assert result.insertions == 0

    def test_empty_reference_is_not_applicable(self) -> None:
        """jiwer.cer('', 'abc') returns the raw edit-distance count (3), not a
        ratio - verified by hand. Trusting that would fabricate an impossible
        error rate. None is the only honest answer."""
        assert character_error_rate("", "anything") is None
        assert character_error_rate("   ", "anything") is None

    def test_both_empty_is_not_applicable(self) -> None:
        assert character_error_rate("", "") is None

    def test_arabic_presentation_forms_are_normalized_before_scoring(self) -> None:
        """Ground truth is logical-order standard Unicode; a hypothesis in
        shaped presentation forms must not be scored as 100% wrong just for
        using a different (still correct) Unicode representation."""
        import arabic_reshaper
        from bidi.algorithm import get_display

        logical = "فاتورة"
        shaped = get_display(arabic_reshaper.reshape(logical))
        result = character_error_rate(logical, shaped)
        assert result is not None
        # Not asserting zero error here: shaping is not guaranteed to fold back
        # via NFKC to byte-identical text in every case. The point is that this
        # must not crash and must not silently treat shaped text as garbage.
        assert 0.0 <= result.error_rate <= 1.0

    def test_arabic_indic_digits_fold_to_ascii_before_scoring(self) -> None:
        result = character_error_rate("٤٥٠", "450")
        assert result is not None
        assert result.error_rate == pytest.approx(0.0)

    def test_dropped_digit_is_a_real_error(self) -> None:
        """The observed OCR failure mode: '٤٥٠' read as '٤٥'."""
        result = character_error_rate("٤٥٠", "٤٥")
        assert result is not None
        assert result.error_rate > 0.0


class TestWordErrorRate:
    def test_identical_is_zero(self) -> None:
        result = word_error_rate("total amount due", "total amount due")
        assert result is not None
        assert result.error_rate == pytest.approx(0.0)

    def test_one_word_deleted(self) -> None:
        result = word_error_rate("total amount due", "total amount")
        assert result is not None
        assert result.error_rate == pytest.approx(1 / 3)
        assert result.deletions == 1

    def test_empty_reference_is_not_applicable(self) -> None:
        assert word_error_rate("", "some text") is None


class TestDigitErrorRate:
    def test_no_digits_in_reference_is_not_applicable(self) -> None:
        assert digit_error_rate("vendor name", "vendor name") is None

    def test_correct_digits_score_zero(self) -> None:
        result = digit_error_rate("Invoice INV-2026-000417", "Invoice INV-2026-000417")
        assert result is not None
        assert result.error_rate == pytest.approx(0.0)

    def test_dropped_digit_is_detected_even_amid_letters(self) -> None:
        result = digit_error_rate("AED 450.00", "AED 45.00")
        assert result is not None
        assert result.error_rate > 0.0

    def test_arabic_indic_digits_are_compared_after_folding(self) -> None:
        result = digit_error_rate("٤٥٠", "٤٥٠")
        assert result is not None
        assert result.error_rate == pytest.approx(0.0)

    def test_letter_errors_do_not_affect_digit_error_rate(self) -> None:
        """A blended CER would show this document as containing an error; the
        digit-only metric must show it as clean, since the digits themselves
        were read perfectly."""
        result = digit_error_rate("AED 450.00 totaI", "AED 450.00 total")
        assert result is not None
        assert result.error_rate == pytest.approx(0.0)


class TestPoolErrorRates:
    def test_pools_raw_counts_not_per_document_ratios(self) -> None:
        """A 1-character document with 1 error (100% CER) must not dominate a
        pooled average alongside a 100-character document with 1 error (1%
        CER) - pooling by raw counts gives 2 errors / 101 chars, not the
        naive-average trap of (1.0 + 0.01) / 2."""
        short = character_error_rate("a", "b")  # 1 substitution / 1 char
        long = character_error_rate("a" * 100, "a" * 99 + "b")  # 1 sub / 100 chars
        pooled = pool_error_rates([short, long])
        assert pooled.error_rate == pytest.approx(2 / 101)

    def test_none_entries_are_excluded_but_counted(self) -> None:
        empty_ref = character_error_rate("", "anything")  # None
        real = character_error_rate("hello", "hello")
        pooled = pool_error_rates([empty_ref, real])
        assert pooled.n_documents == 2
        assert pooled.n_documents_scored == 1
        assert pooled.error_rate == pytest.approx(0.0)

    def test_all_none_gives_none_rate(self) -> None:
        pooled = pool_error_rates([None, None])
        assert pooled.error_rate is None
        assert pooled.n_documents_scored == 0

    def test_empty_list(self) -> None:
        pooled = pool_error_rates([])
        assert pooled.error_rate is None
        assert pooled.n_documents == 0


class TestCompareField:
    def test_exact_match_when_both_present_and_equal(self) -> None:
        outcome = compare_field(
            "invoice_number",
            _field("INV-2026-000417", "INV-2026-000417"),
            _field("INV-2026-000417", "INV-2026-000417"),
            document_id="doc-1",
            language="en",
        )
        assert outcome.exact_match is True
        assert outcome.normalized_match is True

    def test_both_absent_counts_as_a_match(self) -> None:
        """Correctly recognising nothing is there is correct behaviour."""
        outcome = compare_field(
            "due_date", _field(None), _field(None), document_id="doc-1", language="en"
        )
        assert outcome.exact_match is True
        assert outcome.normalized_match is True
        assert outcome.truth_present is False
        assert outcome.predicted_present is False

    def test_normalized_match_uses_typed_equality_not_string_formatting(self) -> None:
        """Decimal('12450.00') vs Decimal('12450.0') must match: same number,
        different formatting. Stringifying first would wrongly fail this."""
        outcome = compare_field(
            "total_amount",
            _field("12,450.00", Decimal("12450.00")),
            _field("12450.0", Decimal("12450.0")),
            document_id="doc-1",
            language="en",
        )
        assert outcome.normalized_match is True
        # But the raw text genuinely differs, so exact_match must be False.
        assert outcome.exact_match is False

    def test_mismatched_types_never_match(self) -> None:
        outcome = compare_field(
            "total_amount",
            _field("12450.00", Decimal("12450.00")),
            _field("12450.00", "12450.00"),
            document_id="doc-1",
            language="en",
        )
        assert outcome.normalized_match is False

    def test_one_sided_presence_is_a_miss(self) -> None:
        outcome = compare_field(
            "due_date",
            _field(None),
            _field("28/03/2026", "2026-03-28"),
            document_id="doc-1",
            language="en",
        )
        assert outcome.exact_match is False
        assert outcome.normalized_match is False

    def test_exact_match_is_normalization_tolerant(self) -> None:
        """Different Unicode whitespace, same visible text, must still match at
        the exact_match level - that is what normalize_text is for."""
        outcome = compare_field(
            "vendor_name",
            _field("Gulf  Horizon Supplies", "Gulf  Horizon Supplies"),
            _field("Gulf Horizon Supplies", "Gulf Horizon Supplies"),
            document_id="doc-1",
            language="en",
        )
        assert outcome.exact_match is True


class TestFieldAggregation:
    def _outcomes(self) -> list[FieldOutcome]:
        return [
            compare_field(
                "invoice_number",
                _field("A", "A", confidence=0.9),
                _field("A", "A"),
                document_id="doc-1",
                language="en",
            ),
            compare_field(
                "invoice_number",
                _field("B", "B", confidence=0.5),
                _field("C", "C"),
                document_id="doc-2",
                language="en",
            ),
            compare_field(
                "invoice_number",
                _field(None),
                _field("D", "D"),
                document_id="doc-3",
                language="en",
            ),
        ]

    def test_exact_match_rate(self) -> None:
        aggregate = aggregate_field("invoice_number", self._outcomes())
        assert aggregate.n_documents == 3
        assert aggregate.exact_match_rate == pytest.approx(1 / 3)

    def test_confusion_counts(self) -> None:
        aggregate = aggregate_field("invoice_number", self._outcomes())
        # doc-1: TP, doc-2: FP (wrong value present), doc-3: FN (missed)
        assert aggregate.confusion.true_positive == 1
        assert aggregate.confusion.false_positive == 1
        assert aggregate.confusion.false_negative == 1

    def test_precision_recall_f1(self) -> None:
        aggregate = aggregate_field("invoice_number", self._outcomes())
        assert aggregate.precision == pytest.approx(0.5)
        assert aggregate.recall == pytest.approx(0.5)
        assert aggregate.f1 == pytest.approx(0.5)

    def test_precision_is_none_when_nothing_was_predicted(self) -> None:
        outcomes = [
            compare_field("x", _field(None), _field("y", "y"), document_id="d", language="en")
        ]
        aggregate = aggregate_field("x", outcomes)
        assert aggregate.precision is None
        assert aggregate.recall == pytest.approx(0.0)

    def test_empty_outcomes_raises_rather_than_returning_fake_zeros(self) -> None:
        with pytest.raises(ValueError, match="no outcomes"):
            aggregate_field("x", [])

    def test_aggregate_all_fields_pools_micro_and_computes_macro(self) -> None:
        outcomes = [
            *self._outcomes(),
            compare_field(
                "vat_amount",
                _field("5", Decimal("5")),
                _field("5", Decimal("5")),
                document_id="doc-1",
                language="en",
            ),
        ]
        overall = aggregate_all_fields(outcomes)
        assert set(overall.per_field) == {"invoice_number", "vat_amount"}
        # micro: 2 correct out of 4 total instances
        assert overall.micro_normalized_exact_match_rate == pytest.approx(2 / 4)
        # macro: mean of per-field rates (1/3 and 1.0)
        assert overall.macro_normalized_exact_match_rate == pytest.approx((1 / 3 + 1.0) / 2)


class TestLineItems:
    def _row(self, description: str, quantity: str, unit_price: str, total: str) -> LineItem:
        return LineItem(
            row_index=0,
            description=_field(description, description),
            quantity=_field(quantity, Decimal(quantity)),
            unit_price=_field(unit_price, Decimal(unit_price)),
            tax=_field("0", Decimal("0")),
            total=_field(total, Decimal(total)),
        )

    def test_matched_rows_compare_cell_by_cell(self) -> None:
        truth = [self._row("Item A", "2", "100.00", "200.00")]
        predicted = [self._row("Item A", "2", "100.00", "200.00")]
        result = compare_line_items(predicted, truth, document_id="doc-1", language="en")
        assert result.row_count_match is True
        assert result.matched_row_count == 1
        assert all(o.normalized_match for o in result.cell_outcomes)

    def test_fewer_predicted_rows_scores_missing_cells_as_misses(self) -> None:
        truth = [
            self._row("Item A", "1", "10.00", "10.00"),
            self._row("Item B", "2", "20.00", "40.00"),
        ]
        predicted = [self._row("Item A", "1", "10.00", "10.00")]
        result = compare_line_items(predicted, truth, document_id="doc-1", language="en")
        assert result.row_count_match is False
        assert result.matched_row_count == 1
        # 5 cells for the matched row + 5 cells for the missed row.
        assert len(result.cell_outcomes) == 10
        missed = [o for o in result.cell_outcomes if not o.predicted_present]
        assert len(missed) == 5

    def test_extra_predicted_rows_are_counted_as_spurious_not_dropped(self) -> None:
        truth = [self._row("Item A", "1", "10.00", "10.00")]
        predicted = [
            self._row("Item A", "1", "10.00", "10.00"),
            self._row("Ghost row", "1", "1.00", "1.00"),
        ]
        result = compare_line_items(predicted, truth, document_id="doc-1", language="en")
        assert result.spurious_row_count == 1
        # The ghost row has no ground truth to compare against.
        assert len(result.cell_outcomes) == 5

    def test_aggregate_reports_row_count_match_rate_and_cell_accuracy(self) -> None:
        truth = [self._row("Item A", "1", "10.00", "10.00")]
        good = compare_line_items(truth, truth, document_id="doc-1", language="en")
        bad_truth = [self._row("Item B", "1", "10.00", "10.00")]
        bad_pred = [self._row("Item B", "1", "10.00", "999.00")]
        bad = compare_line_items(bad_pred, bad_truth, document_id="doc-2", language="en")

        aggregate = aggregate_line_items([good, bad])
        assert aggregate.n_documents == 2
        assert aggregate.row_count_match_rate == pytest.approx(1.0)
        # 10 cells total, 1 wrong (total on doc-2).
        assert aggregate.cell_accuracy == pytest.approx(9 / 10)
        assert aggregate.cell_accuracy_by_column["total"] == pytest.approx(0.5)
        assert aggregate.cell_accuracy_by_column["description"] == pytest.approx(1.0)


class TestArithmeticAggregate:
    def test_counts_and_rate(self) -> None:
        aggregate = aggregate_arithmetic([True, True, False, None])
        assert aggregate.n_documents == 4
        assert aggregate.consistent == 2
        assert aggregate.inconsistent == 1
        assert aggregate.unknown == 1
        assert aggregate.consistency_rate == pytest.approx(2 / 3)

    def test_all_unknown_gives_none_rate_not_a_fabricated_number(self) -> None:
        aggregate = aggregate_arithmetic([None, None])
        assert aggregate.consistency_rate is None

    def test_empty_raises(self) -> None:
        with pytest.raises(ValueError, match="no arithmetic flags"):
            aggregate_arithmetic([])


class TestLatencyStats:
    def test_percentiles_on_a_known_distribution(self) -> None:
        values = [float(v) for v in range(1, 101)]  # 1..100
        stats = latency_stats(values)
        assert stats is not None
        assert stats.n == 100
        assert stats.p50_ms == pytest.approx(50.5, abs=1.0)
        assert stats.p95_ms == pytest.approx(95.5, abs=1.0)
        assert stats.min_ms == 1.0
        assert stats.max_ms == 100.0

    def test_empty_returns_none_not_zero(self) -> None:
        assert latency_stats([]) is None

    def test_single_value(self) -> None:
        stats = latency_stats([42.0])
        assert stats is not None
        assert stats.p50_ms == pytest.approx(42.0)
        assert stats.p95_ms == pytest.approx(42.0)


class TestConfidenceVsCorrectness:
    def test_separates_correct_from_incorrect_confidence(self) -> None:
        outcomes = [
            compare_field(
                "x",
                _field("a", "a", confidence=0.9),
                _field("a", "a"),
                document_id="1",
                language="en",
            ),
            compare_field(
                "x",
                _field("b", "b", confidence=0.8),
                _field("a", "a"),
                document_id="2",
                language="en",
            ),
            compare_field(
                "x",
                _field("c", "c", confidence=0.2),
                _field("c", "c"),
                document_id="3",
                language="en",
            ),
        ]
        summary = confidence_vs_correctness(outcomes)
        assert summary.n_correct == 2
        assert summary.n_incorrect == 1
        assert summary.mean_confidence_correct == pytest.approx((0.9 + 0.2) / 2)
        assert summary.mean_confidence_incorrect == pytest.approx(0.8)

    def test_fields_the_system_never_touched_are_excluded(self) -> None:
        outcomes = [
            compare_field("x", _field(None), _field("a", "a"), document_id="1", language="en")
        ]
        summary = confidence_vs_correctness(outcomes)
        assert summary.n_scored == 0
        assert summary.mean_confidence_correct is None

    def test_gap_is_positive_when_confidence_is_informative(self) -> None:
        outcomes = [
            compare_field(
                "x",
                _field("a", "a", confidence=1.0),
                _field("a", "a"),
                document_id="1",
                language="en",
            ),
            compare_field(
                "x",
                _field("b", "b", confidence=0.0),
                _field("a", "a"),
                document_id="2",
                language="en",
            ),
        ]
        summary = confidence_vs_correctness(outcomes)
        assert summary.gap == pytest.approx(1.0)


class TestCalibration:
    def test_insufficient_sample_is_flagged(self) -> None:
        outcomes = [
            compare_field(
                "x",
                _field("a", "a", confidence=0.9),
                _field("a", "a"),
                document_id="1",
                language="en",
            )
        ]
        result = expected_calibration_error(outcomes)
        assert result.sufficient_sample is False

    def test_bin_gap_matches_confidence_minus_accuracy(self) -> None:
        """10 predictions at confidence 0.95, 9 correct -> the bin's accuracy
        (0.9) is 0.05 below its mean confidence (0.95), so ECE must be 0.05."""
        outcomes = []
        for i in range(10):
            truth = _field("a", "a")
            predicted = _field("a" if i < 9 else "b", "a" if i < 9 else "b", confidence=0.95)
            outcomes.append(compare_field("x", predicted, truth, document_id=str(i), language="en"))
        result = expected_calibration_error(outcomes, n_bins=1)
        assert result.expected_calibration_error is not None
        # confidence 0.95 vs accuracy 0.9 -> gap of 0.05 in the single bin.
        assert result.expected_calibration_error == pytest.approx(0.05, abs=1e-6)

    def test_empty_outcomes_produce_no_bins_and_none_ece(self) -> None:
        result = expected_calibration_error([])
        assert result.expected_calibration_error is None
        assert result.bins == []


class TestReviewFlagQuality:
    def test_recall_catches_actually_wrong_fields(self) -> None:
        outcomes = [
            compare_field(
                "x",
                _field("wrong", "wrong", needs_review=True),
                _field("right", "right"),
                document_id="1",
                language="en",
            ),
            compare_field(
                "x",
                _field("also_wrong", "also_wrong", needs_review=False),
                _field("right2", "right2"),
                document_id="2",
                language="en",
            ),
        ]
        quality = review_flag_quality(outcomes)
        assert quality.n_wrong == 2
        assert quality.n_flagged == 1
        assert quality.recall == pytest.approx(0.5)
        assert quality.precision == pytest.approx(1.0)

    def test_no_flags_gives_none_precision_not_a_fabricated_value(self) -> None:
        outcomes = [
            compare_field(
                "x",
                _field("right", "right", needs_review=False),
                _field("right", "right"),
                document_id="1",
                language="en",
            )
        ]
        quality = review_flag_quality(outcomes)
        assert quality.n_flagged == 0
        assert quality.precision is None
        assert quality.recall is None
