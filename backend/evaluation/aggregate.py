"""Turns raw per-document results into per-language and overall summaries.

Every aggregate here — OCR error rates, field metrics, line items, arithmetic,
latency, confidence, calibration — is built by calling the pure functions in
``evaluation.metrics`` on the appropriate slice of documents. Nothing in this
module computes a metric itself; it only decides *which documents* feed which
summary (per language, and pooled across all three for "overall").
"""

from __future__ import annotations

from dataclasses import dataclass

from evaluation.metrics import (
    ArithmeticAggregate,
    CalibrationResult,
    ConfidenceCorrectnessSummary,
    LatencyStats,
    LineItemAggregate,
    OverallFieldMetrics,
    PooledErrorRate,
    ReviewFlagQuality,
    aggregate_all_fields,
    aggregate_arithmetic,
    aggregate_line_items,
    confidence_vs_correctness,
    expected_calibration_error,
    latency_stats,
    pool_error_rates,
    review_flag_quality,
)
from evaluation.runner import DocumentEvalResult

LANGUAGES: tuple[str, ...] = ("en", "ar", "mixed")


@dataclass(frozen=True)
class LanguageReport:
    """Every metric, scoped to one language slice (or "overall")."""

    scope: str
    n_documents: int

    ocr_cer: PooledErrorRate
    ocr_wer: PooledErrorRate
    ocr_digit_error_rate: PooledErrorRate

    fields: OverallFieldMetrics
    oracle_fields: OverallFieldMetrics

    line_items: LineItemAggregate
    oracle_line_items: LineItemAggregate

    arithmetic: ArithmeticAggregate
    oracle_arithmetic: ArithmeticAggregate

    latency_total_ms: LatencyStats | None
    latency_ocr_ms: LatencyStats | None
    latency_extract_ms: LatencyStats | None

    confidence: ConfidenceCorrectnessSummary
    calibration: CalibrationResult
    review: ReviewFlagQuality


def _stage_latencies(results: list[DocumentEvalResult], stage: str) -> list[float]:
    return [float(result.timings_ms[stage]) for result in results if stage in result.timings_ms]


def aggregate_language(scope: str, results: list[DocumentEvalResult]) -> LanguageReport | None:
    """Aggregate one slice of documents, or ``None`` if the slice is empty.

    ``None`` rather than a report full of zeros: a language with zero
    successfully-scored documents (every one of them failed the pipeline) has
    nothing to report, and a report is not the place to imply otherwise.
    """
    if not results:
        return None

    all_field_outcomes = [outcome for result in results for outcome in result.field_outcomes]

    return LanguageReport(
        scope=scope,
        n_documents=len(results),
        ocr_cer=pool_error_rates([result.cer for result in results]),
        ocr_wer=pool_error_rates([result.wer for result in results]),
        ocr_digit_error_rate=pool_error_rates([result.digit_cer for result in results]),
        fields=aggregate_all_fields(all_field_outcomes),
        oracle_fields=aggregate_all_fields(
            [outcome for result in results for outcome in result.oracle_field_outcomes]
        ),
        line_items=aggregate_line_items([result.line_items for result in results]),
        oracle_line_items=aggregate_line_items([result.oracle_line_items for result in results]),
        arithmetic=aggregate_arithmetic([result.arithmetic_consistent for result in results]),
        oracle_arithmetic=aggregate_arithmetic(
            [result.oracle_arithmetic_consistent for result in results]
        ),
        latency_total_ms=latency_stats(_stage_latencies(results, "total")),
        latency_ocr_ms=latency_stats(_stage_latencies(results, "ocr")),
        latency_extract_ms=latency_stats(_stage_latencies(results, "extract")),
        confidence=confidence_vs_correctness(all_field_outcomes),
        calibration=expected_calibration_error(all_field_outcomes),
        review=review_flag_quality(all_field_outcomes),
    )


@dataclass(frozen=True)
class AggregatedRun:
    """Every language's report, plus the pooled "overall" report."""

    overall: LanguageReport
    by_language: dict[str, LanguageReport]
    """Only languages with at least one successfully-scored document."""


def aggregate_run(results: list[DocumentEvalResult]) -> AggregatedRun | None:
    """Build every language's report and the overall pooled report.

    Returns ``None`` when there are no successfully-scored documents at all -
    the caller (the report module) is responsible for surfacing that as a
    top-level failure state rather than rendering an empty report.
    """
    overall = aggregate_language("overall", results)
    if overall is None:
        return None

    by_language: dict[str, LanguageReport] = {}
    for language in LANGUAGES:
        subset = [result for result in results if result.language == language]
        report = aggregate_language(language, subset)
        if report is not None:
            by_language[language] = report

    return AggregatedRun(overall=overall, by_language=by_language)
