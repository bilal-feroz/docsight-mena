"""Field-level extraction metrics.

Two distinct notions of "correct" are scored, and the report never blurs them:

``exact_match``
    Compares :attr:`ExtractedField.value` — the verbatim text as it appeared on
    the page — after the same :func:`normalize_text` the runtime pipeline uses.
    This measures "did we read the text right."

``normalized_match``
    Compares :attr:`ExtractedField.normalized_value` — the typed value (a
    ``Decimal``, a ``date``, an enum member) — by direct equality, never by
    stringifying first. Stringifying a ``Decimal`` before comparing would make
    ``Decimal("12450.00")`` and ``Decimal("12450.0")`` register as different
    values even though they are the same number; comparing the typed objects
    avoids that formatting trap entirely. This measures "did we get the value a
    downstream system would actually compute with."

A field where both prediction and ground truth are absent counts as a match for
accuracy purposes (correctly recognising nothing is there is correct behaviour)
but is excluded from precision/recall/F1, per docs/evaluation-plan.md: those
metrics are about the fields that were supposed to have a value.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from docsight.schemas.invoice import ExtractedField
from docsight.text import normalize_text


@dataclass(frozen=True)
class FieldOutcome:
    """One field, compared on one document."""

    field_name: str
    document_id: str
    language: str
    truth_present: bool
    predicted_present: bool
    exact_match: bool
    normalized_match: bool
    confidence: float
    needs_review: bool
    truth_value: str | None
    predicted_value: str | None
    truth_normalized: str | None
    """String form of the typed ground-truth value, for reporting only —
    comparison itself uses the typed objects, never this string."""
    predicted_normalized: str | None


def _values_equal_as_text(predicted: str | None, truth: str | None) -> bool:
    if predicted is None and truth is None:
        return True
    if predicted is None or truth is None:
        return False
    return normalize_text(predicted) == normalize_text(truth)


def _normalized_equal(predicted: object, truth: object) -> bool:
    """Typed equality. Never stringifies before comparing."""
    if predicted is None and truth is None:
        return True
    if predicted is None or truth is None:
        return False
    if type(predicted) is not type(truth):
        # A type mismatch between predicted and ground-truth normalized values
        # is itself a bug worth surfacing as a miss, not something to paper
        # over with a lenient cross-type comparison.
        return False
    return bool(predicted == truth)


def compare_field(
    field_name: str,
    predicted: ExtractedField[Any],
    truth: ExtractedField[Any],
    *,
    document_id: str,
    language: str,
) -> FieldOutcome:
    """Compare one field. Accepts any ``ExtractedField[...]`` instantiation:
    this is a boundary function called with description (``str``), money
    (``Decimal``), dates and enums alike, and it only ever reads through
    ``.value``/``.normalized_value``, never the type parameter itself."""
    return FieldOutcome(
        field_name=field_name,
        document_id=document_id,
        language=language,
        truth_present=truth.value is not None,
        predicted_present=predicted.value is not None,
        exact_match=_values_equal_as_text(predicted.value, truth.value),
        normalized_match=_normalized_equal(predicted.normalized_value, truth.normalized_value),
        confidence=predicted.confidence,
        needs_review=predicted.needs_review,
        truth_value=truth.value,
        predicted_value=predicted.value,
        truth_normalized=None if truth.normalized_value is None else str(truth.normalized_value),
        predicted_normalized=(
            None if predicted.normalized_value is None else str(predicted.normalized_value)
        ),
    )


@dataclass(frozen=True)
class ConfusionCounts:
    """Pooled true/false positive/negative counts for precision/recall/F1.

    A field is a **true positive** when both sides have a value and the typed
    values match; a **false positive** when the system produced a value that is
    wrong or that ground truth says should be absent; a **false negative** when
    ground truth has a value the system failed to produce; a **true negative**
    when both sides correctly have nothing.
    """

    true_positive: int = 0
    false_positive: int = 0
    false_negative: int = 0
    true_negative: int = 0

    @property
    def precision(self) -> float | None:
        denominator = self.true_positive + self.false_positive
        return None if denominator == 0 else self.true_positive / denominator

    @property
    def recall(self) -> float | None:
        denominator = self.true_positive + self.false_negative
        return None if denominator == 0 else self.true_positive / denominator

    @property
    def f1(self) -> float | None:
        precision, recall = self.precision, self.recall
        if precision is None or recall is None or (precision + recall) == 0:
            return None
        return 2 * precision * recall / (precision + recall)

    def __add__(self, other: ConfusionCounts) -> ConfusionCounts:
        return ConfusionCounts(
            true_positive=self.true_positive + other.true_positive,
            false_positive=self.false_positive + other.false_positive,
            false_negative=self.false_negative + other.false_negative,
            true_negative=self.true_negative + other.true_negative,
        )


def _confusion_of(outcome: FieldOutcome) -> ConfusionCounts:
    if outcome.truth_present and outcome.predicted_present:
        if outcome.normalized_match:
            return ConfusionCounts(true_positive=1)
        return ConfusionCounts(false_positive=1)
    if outcome.truth_present and not outcome.predicted_present:
        return ConfusionCounts(false_negative=1)
    if not outcome.truth_present and outcome.predicted_present:
        # The system emitted a value ground truth says should not exist.
        return ConfusionCounts(false_positive=1)
    return ConfusionCounts(true_negative=1)


@dataclass(frozen=True)
class FieldAggregate:
    """Metrics for one field, pooled across every document it was scored on."""

    field_name: str
    n_documents: int
    exact_match_rate: float
    normalized_exact_match_rate: float
    """This is "per-field accuracy": the fraction of documents where the typed
    value matched (including correct both-absent)."""
    confusion: ConfusionCounts = field(default_factory=ConfusionCounts)

    @property
    def precision(self) -> float | None:
        return self.confusion.precision

    @property
    def recall(self) -> float | None:
        return self.confusion.recall

    @property
    def f1(self) -> float | None:
        return self.confusion.f1


def aggregate_field(field_name: str, outcomes: list[FieldOutcome]) -> FieldAggregate:
    if not outcomes:
        raise ValueError(f"no outcomes to aggregate for field {field_name!r}")

    confusion = ConfusionCounts()
    for outcome in outcomes:
        confusion = confusion + _confusion_of(outcome)

    n = len(outcomes)
    return FieldAggregate(
        field_name=field_name,
        n_documents=n,
        exact_match_rate=sum(o.exact_match for o in outcomes) / n,
        normalized_exact_match_rate=sum(o.normalized_match for o in outcomes) / n,
        confusion=confusion,
    )


@dataclass(frozen=True)
class OverallFieldMetrics:
    """Every field's aggregate, plus pooled (micro-averaged) totals.

    "Field-level exact match" as a single headline number is the **micro**
    average — matches pooled over every (document, field) pair — not a macro
    average across fields. Micro-averaging weights by how often a field is
    actually scored rather than treating a field that appears once the same as
    one scored on every document; this is stated explicitly because the two
    definitions can diverge and a report must say which one it used.
    """

    per_field: dict[str, FieldAggregate]
    micro_exact_match_rate: float
    micro_normalized_exact_match_rate: float
    macro_exact_match_rate: float
    macro_normalized_exact_match_rate: float
    confusion: ConfusionCounts

    @property
    def precision(self) -> float | None:
        return self.confusion.precision

    @property
    def recall(self) -> float | None:
        return self.confusion.recall

    @property
    def f1(self) -> float | None:
        return self.confusion.f1


def aggregate_all_fields(outcomes: list[FieldOutcome]) -> OverallFieldMetrics:
    if not outcomes:
        raise ValueError("no field outcomes to aggregate")

    by_field: dict[str, list[FieldOutcome]] = {}
    for outcome in outcomes:
        by_field.setdefault(outcome.field_name, []).append(outcome)

    per_field = {name: aggregate_field(name, items) for name, items in by_field.items()}

    confusion = ConfusionCounts()
    for outcome in outcomes:
        confusion = confusion + _confusion_of(outcome)

    n = len(outcomes)
    return OverallFieldMetrics(
        per_field=per_field,
        micro_exact_match_rate=sum(o.exact_match for o in outcomes) / n,
        micro_normalized_exact_match_rate=sum(o.normalized_match for o in outcomes) / n,
        macro_exact_match_rate=sum(a.exact_match_rate for a in per_field.values()) / len(per_field),
        macro_normalized_exact_match_rate=sum(
            a.normalized_exact_match_rate for a in per_field.values()
        )
        / len(per_field),
        confusion=confusion,
    )
