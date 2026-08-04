"""Unit tests for per-language and overall aggregation.

Built from hand-constructed :class:`DocumentEvalResult` fixtures, not from a
real pipeline run — this tests the aggregation *logic* (which documents feed
which summary), not extraction or OCR quality.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from docsight.schemas.enums import ExtractionMethod
from docsight.schemas.invoice import ExtractedField, LineItem
from evaluation.aggregate import aggregate_language, aggregate_run
from evaluation.metrics import character_error_rate, compare_field, compare_line_items
from evaluation.runner import DocumentEvalResult


def _field(
    value: str | None, normalized: object = None, *, confidence: float = 0.9
) -> ExtractedField[Any]:
    return ExtractedField(
        value=value,
        normalized_value=normalized,
        confidence=confidence,
        extraction_method=ExtractionMethod.LABEL_MATCH if value else ExtractionMethod.NONE,
    )


def _line_item(total: str) -> LineItem:
    return LineItem(row_index=0, total=_field(total, Decimal(total)))


def _result(
    doc_id: str,
    language: str,
    *,
    field_correct: bool = True,
    total_ms: int = 100,
    ocr_ms: int = 50,
    extract_ms: int = 20,
    arithmetic: bool | None = True,
) -> DocumentEvalResult:
    predicted_value = "A" if field_correct else "WRONG"
    field_outcomes = [
        compare_field(
            "invoice_number",
            _field(predicted_value, predicted_value),
            _field("A", "A"),
            document_id=doc_id,
            language=language,
        )
    ]
    # The oracle side is always built as a perfect match, deliberately
    # independent of `field_correct` - it is a *different* pipeline run
    # (perfect OCR) and must never be assumed to inherit the real run's errors.
    oracle_field_outcomes = [
        compare_field(
            "invoice_number",
            _field("A", "A"),
            _field("A", "A"),
            document_id=doc_id,
            language=language,
        )
    ]
    truth_items = [_line_item("10.00")]
    pred_items = [_line_item("10.00" if field_correct else "99.00")]
    line_items = compare_line_items(pred_items, truth_items, document_id=doc_id, language=language)
    oracle_line_items = compare_line_items(
        truth_items, truth_items, document_id=doc_id, language=language
    )

    return DocumentEvalResult(
        doc_id=doc_id,
        language=language,
        seed=1,
        cer=character_error_rate("hello world", "hello world" if field_correct else "hxllo world"),
        wer=character_error_rate("hello world", "hello world"),
        digit_cer=None,
        field_outcomes=field_outcomes,
        line_items=line_items,
        arithmetic_consistent=arithmetic,
        oracle_field_outcomes=oracle_field_outcomes,
        oracle_line_items=oracle_line_items,
        oracle_arithmetic_consistent=True,
        timings_ms={"total": total_ms, "ocr": ocr_ms, "extract": extract_ms},
        oracle_timings_ms={"total": 10, "ocr": 1, "extract": 5},
    )


class TestAggregateLanguage:
    def test_empty_input_returns_none(self) -> None:
        assert aggregate_language("en", []) is None

    def test_basic_counts(self) -> None:
        results = [_result("d1", "en"), _result("d2", "en", field_correct=False)]
        report = aggregate_language("en", results)
        assert report is not None
        assert report.n_documents == 2
        assert report.fields.micro_normalized_exact_match_rate == pytest.approx(0.5)

    def test_latency_stats_pulled_from_real_timings_not_oracle(self) -> None:
        results = [_result("d1", "en", total_ms=100), _result("d2", "en", total_ms=200)]
        report = aggregate_language("en", results)
        assert report is not None
        assert report.latency_total_ms is not None
        assert report.latency_total_ms.n == 2
        assert report.latency_total_ms.mean_ms == pytest.approx(150.0)

    def test_arithmetic_aggregate_handles_mixed_flags(self) -> None:
        results = [
            _result("d1", "en", arithmetic=True),
            _result("d2", "en", arithmetic=False),
            _result("d3", "en", arithmetic=None),
        ]
        report = aggregate_language("en", results)
        assert report is not None
        assert report.arithmetic.consistent == 1
        assert report.arithmetic.inconsistent == 1
        assert report.arithmetic.unknown == 1

    def test_ocr_error_rates_are_pooled(self) -> None:
        results = [
            _result("d1", "en", field_correct=True),
            _result("d2", "en", field_correct=False),
        ]
        report = aggregate_language("en", results)
        assert report is not None
        assert report.ocr_cer.n_documents_scored == 2

    def test_oracle_aggregates_are_separate_from_real(self) -> None:
        """Oracle-baseline numbers must never be copied from the real result -
        this test uses a fixture where they are deliberately built from a
        different (always-perfect) source and checks they stay independent."""
        results = [_result("d1", "en", field_correct=False)]
        report = aggregate_language("en", results)
        assert report is not None
        # The real result is wrong (field_correct=False); the oracle fixture is
        # always constructed as correct.
        assert report.fields.micro_normalized_exact_match_rate == pytest.approx(0.0)
        assert report.oracle_fields.micro_normalized_exact_match_rate == pytest.approx(1.0)


class TestAggregateRun:
    def test_none_when_nothing_succeeded(self) -> None:
        assert aggregate_run([]) is None

    def test_overall_pools_every_language(self) -> None:
        results = [
            _result("e1", "en"),
            _result("a1", "ar"),
            _result("m1", "mixed"),
        ]
        run = aggregate_run(results)
        assert run is not None
        assert run.overall.n_documents == 3
        assert set(run.by_language) == {"en", "ar", "mixed"}
        assert run.by_language["en"].n_documents == 1

    def test_missing_language_is_absent_not_a_fabricated_zero(self) -> None:
        """A language with zero successfully-scored documents must not appear
        in by_language with fake zero metrics - it must simply be absent, and
        the report layer is responsible for stating that explicitly."""
        results = [_result("e1", "en"), _result("e2", "en")]
        run = aggregate_run(results)
        assert run is not None
        assert "ar" not in run.by_language
        assert "mixed" not in run.by_language
        assert run.overall.n_documents == 2
