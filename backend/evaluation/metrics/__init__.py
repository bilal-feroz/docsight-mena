"""Evaluation metrics.

Every function here is pure: inputs in, a typed result out, no I/O and no
dependency on the pipeline having actually run. That is what makes them unit
testable with small hand-built fixtures rather than requiring OCR models or a
generated corpus (docs/evaluation-plan.md's guardrail against fabrication
starts here — a metric whose correctness cannot be checked in isolation cannot
be trusted in a report).
"""

from __future__ import annotations

from evaluation.metrics.arithmetic import ArithmeticAggregate, aggregate_arithmetic
from evaluation.metrics.confidence import (
    MIN_SAMPLES_FOR_CALIBRATION,
    CalibrationBin,
    CalibrationResult,
    ConfidenceCorrectnessSummary,
    ReviewFlagQuality,
    confidence_vs_correctness,
    expected_calibration_error,
    review_flag_quality,
)
from evaluation.metrics.fields import (
    ConfusionCounts,
    FieldAggregate,
    FieldOutcome,
    OverallFieldMetrics,
    aggregate_all_fields,
    aggregate_field,
    compare_field,
)
from evaluation.metrics.latency import LatencyStats, latency_stats
from evaluation.metrics.line_items import (
    CELL_NAMES,
    LineItemAggregate,
    LineItemDocResult,
    aggregate_line_items,
    compare_line_items,
)
from evaluation.metrics.text import (
    ErrorRateResult,
    PooledErrorRate,
    character_error_rate,
    digit_error_rate,
    pool_error_rates,
    word_error_rate,
)

__all__ = [
    "CELL_NAMES",
    "MIN_SAMPLES_FOR_CALIBRATION",
    "ArithmeticAggregate",
    "CalibrationBin",
    "CalibrationResult",
    "ConfidenceCorrectnessSummary",
    "ConfusionCounts",
    "ErrorRateResult",
    "FieldAggregate",
    "FieldOutcome",
    "LatencyStats",
    "LineItemAggregate",
    "LineItemDocResult",
    "OverallFieldMetrics",
    "PooledErrorRate",
    "ReviewFlagQuality",
    "aggregate_all_fields",
    "aggregate_arithmetic",
    "aggregate_field",
    "aggregate_line_items",
    "character_error_rate",
    "compare_field",
    "compare_line_items",
    "confidence_vs_correctness",
    "digit_error_rate",
    "expected_calibration_error",
    "latency_stats",
    "pool_error_rates",
    "review_flag_quality",
    "word_error_rate",
]
