"""Confidence-vs-correctness and calibration.

Raw OCR confidence on this stack is known **not** to be calibrated: a correct
"TAX INVOICE" scored 0.651 while badly mangled Arabic scored as high as 0.93
(docs/environment-report.md C3/C3b). This module measures that rather than
assuming it away, and it reports the result cautiously — see
:func:`expected_calibration_error`'s ``sufficient_sample`` flag and
docs/evaluation-plan.md's note that calibration over a corpus this size is
statistically thin. The report must not headline calibration numbers when that
flag is ``False``.

**Review recall is the metric that matters for the product.** A reviewer's
entire value is catching errors; a wrong field that is not flagged is strictly
worse than an over-cautious flag on a correct one.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from evaluation.metrics.fields import FieldOutcome

# Below this many scored instances, a calibration curve is more noise than
# signal. Chosen for this project's scale (a 36-document corpus yields at most
# a few hundred scored field instances) - not a statistically derived cutoff,
# and the report says so rather than presenting it as one.
MIN_SAMPLES_FOR_CALIBRATION = 200

DEFAULT_BIN_COUNT = 10


@dataclass(frozen=True)
class ConfidenceCorrectnessSummary:
    """Mean confidence, split by whether the prediction was actually correct.

    Scored only over fields the system actually attempted (predicted a value),
    since a field the system never touched carries no meaningful confidence
    reading — the default 0.0 on an absent field is not "the system was 0%
    confident," it is "the system said nothing."
    """

    n_scored: int
    n_correct: int
    n_incorrect: int
    mean_confidence_correct: float | None
    mean_confidence_incorrect: float | None

    @property
    def gap(self) -> float | None:
        """``mean_confidence_correct - mean_confidence_incorrect``.

        Positive and large is the healthy direction: correct answers should be
        rated more confidently than incorrect ones. A gap near zero or negative
        means confidence carries little or no information about correctness.
        """
        if self.mean_confidence_correct is None or self.mean_confidence_incorrect is None:
            return None
        return self.mean_confidence_correct - self.mean_confidence_incorrect


def confidence_vs_correctness(outcomes: list[FieldOutcome]) -> ConfidenceCorrectnessSummary:
    scored = [outcome for outcome in outcomes if outcome.predicted_present]
    correct = [outcome.confidence for outcome in scored if outcome.normalized_match]
    incorrect = [outcome.confidence for outcome in scored if not outcome.normalized_match]

    return ConfidenceCorrectnessSummary(
        n_scored=len(scored),
        n_correct=len(correct),
        n_incorrect=len(incorrect),
        mean_confidence_correct=float(np.mean(correct)) if correct else None,
        mean_confidence_incorrect=float(np.mean(incorrect)) if incorrect else None,
    )


@dataclass(frozen=True)
class CalibrationBin:
    lower: float
    upper: float
    n: int
    mean_confidence: float | None
    accuracy: float | None


@dataclass(frozen=True)
class CalibrationResult:
    n_scored: int
    expected_calibration_error: float | None
    bins: list[CalibrationBin]
    sufficient_sample: bool
    """``False`` below :data:`MIN_SAMPLES_FOR_CALIBRATION`. The report must not
    headline ``expected_calibration_error`` when this is ``False``."""


def expected_calibration_error(
    outcomes: list[FieldOutcome], *, n_bins: int = DEFAULT_BIN_COUNT
) -> CalibrationResult:
    """Binned ECE over fields the system attempted to extract.

    Standard definition: partition ``[0, 1]`` into equal-width bins, and within
    each bin compare the average predicted confidence to the observed accuracy.
    ECE is the bin-size-weighted mean absolute gap between the two.
    """
    scored = [outcome for outcome in outcomes if outcome.predicted_present]
    sufficient = len(scored) >= MIN_SAMPLES_FOR_CALIBRATION

    if not scored:
        return CalibrationResult(
            n_scored=0, expected_calibration_error=None, bins=[], sufficient_sample=False
        )

    edges = np.linspace(0.0, 1.0, n_bins + 1)
    bins: list[CalibrationBin] = []
    weighted_gap = 0.0
    total = len(scored)

    for index in range(n_bins):
        lower, upper = float(edges[index]), float(edges[index + 1])
        is_last = index == n_bins - 1
        members = [
            outcome
            for outcome in scored
            if (lower <= outcome.confidence < upper) or (is_last and outcome.confidence == upper)
        ]
        if not members:
            bins.append(
                CalibrationBin(lower=lower, upper=upper, n=0, mean_confidence=None, accuracy=None)
            )
            continue

        mean_confidence = float(np.mean([outcome.confidence for outcome in members]))
        accuracy = sum(outcome.normalized_match for outcome in members) / len(members)
        bins.append(
            CalibrationBin(
                lower=lower,
                upper=upper,
                n=len(members),
                mean_confidence=mean_confidence,
                accuracy=accuracy,
            )
        )
        weighted_gap += (len(members) / total) * abs(mean_confidence - accuracy)

    return CalibrationResult(
        n_scored=total,
        expected_calibration_error=weighted_gap,
        bins=bins,
        sufficient_sample=sufficient,
    )


@dataclass(frozen=True)
class ReviewFlagQuality:
    """How well ``needs_review`` catches actually-wrong fields.

    Review recall is ranked above review precision in every report this module
    feeds: a wrong field that is not flagged is the worst possible outcome for
    a reviewer, strictly worse than an unnecessary flag on a correct field.
    """

    n_flagged: int
    n_wrong: int
    n_flagged_and_wrong: int
    precision: float | None
    """Of flagged fields, fraction actually wrong."""
    recall: float | None
    """Of actually-wrong fields, fraction flagged."""


def review_flag_quality(outcomes: list[FieldOutcome]) -> ReviewFlagQuality:
    flagged = [outcome for outcome in outcomes if outcome.needs_review]
    wrong = [outcome for outcome in outcomes if not outcome.normalized_match]
    flagged_and_wrong = [outcome for outcome in flagged if not outcome.normalized_match]

    return ReviewFlagQuality(
        n_flagged=len(flagged),
        n_wrong=len(wrong),
        n_flagged_and_wrong=len(flagged_and_wrong),
        precision=(len(flagged_and_wrong) / len(flagged)) if flagged else None,
        recall=(len(flagged_and_wrong) / len(wrong)) if wrong else None,
    )
