"""Line-item table metrics.

Rows are aligned to ground truth **positionally**, by ``row_index``, not by a
similarity search. That is a deliberate simplification, not an oversight: the
evaluation corpus is undegraded synthetic output (no rotation, no warping,
description via docs/data-strategy.md's v0.1 scope), and the real extraction
pipeline reconstructs rows top-to-bottom in generation order, verified during
development against this same corpus (line-item cell totals were 117/117 on a
comparable positional check). A similarity-based aligner would be needed for a
degraded or real-world corpus; it is not needed here, and building one now would
be solving a problem this corpus does not have.

A row-count mismatch is not silently absorbed: rows beyond the shorter list are
still counted as an aggregate signal (missed or spurious rows), and the report
states the row-count-match rate as its own number rather than letting a missing
row just look like five missed cells with no explanation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from docsight.schemas.invoice import ExtractedField, LineItem
from evaluation.metrics.fields import ConfusionCounts, FieldOutcome, compare_field

CELL_NAMES: tuple[str, ...] = ("description", "quantity", "unit_price", "tax", "total")


@dataclass(frozen=True)
class LineItemDocResult:
    """Line-item comparison for one document."""

    document_id: str
    language: str
    truth_row_count: int
    predicted_row_count: int
    matched_row_count: int
    """``min(truth_row_count, predicted_row_count)`` — rows that could be
    compared cell-by-cell at all."""
    cell_outcomes: list[FieldOutcome]
    """One entry per cell, for matched rows plus truth rows with no predicted
    counterpart (scored as entirely missed). Extra predicted rows beyond the
    truth count have no ground truth to compare against and are not included
    here; they are counted in ``spurious_row_count`` instead."""
    spurious_row_count: int

    @property
    def row_count_match(self) -> bool:
        return self.truth_row_count == self.predicted_row_count


def compare_line_items(
    predicted: list[LineItem],
    truth: list[LineItem],
    *,
    document_id: str,
    language: str,
) -> LineItemDocResult:
    matched = min(len(predicted), len(truth))
    outcomes: list[FieldOutcome] = []

    for index in range(matched):
        pred_row, truth_row = predicted[index], truth[index]
        for cell_name in CELL_NAMES:
            outcomes.append(
                compare_field(
                    f"line_items.{cell_name}",
                    pred_row.fields[cell_name],
                    truth_row.fields[cell_name],
                    document_id=document_id,
                    language=language,
                )
            )

    # Ground-truth rows with no predicted counterpart: every cell is a miss,
    # scored against an empty prediction rather than dropped from the corpus.
    for index in range(matched, len(truth)):
        truth_row = truth[index]
        for cell_name in CELL_NAMES:
            empty: ExtractedField[Any] = ExtractedField()
            outcomes.append(
                compare_field(
                    f"line_items.{cell_name}",
                    empty,
                    truth_row.fields[cell_name],
                    document_id=document_id,
                    language=language,
                )
            )

    spurious = max(0, len(predicted) - len(truth))

    return LineItemDocResult(
        document_id=document_id,
        language=language,
        truth_row_count=len(truth),
        predicted_row_count=len(predicted),
        matched_row_count=matched,
        cell_outcomes=outcomes,
        spurious_row_count=spurious,
    )


@dataclass(frozen=True)
class LineItemAggregate:
    n_documents: int
    documents_with_row_count_match: int
    row_count_match_rate: float
    total_spurious_rows: int
    cell_accuracy: float
    """Pooled cell-level accuracy (normalized/typed match) across every scored
    cell, including cells from unmatched ground-truth rows scored as misses."""
    cell_accuracy_by_column: dict[str, float]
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


def _confusion_for(outcome: FieldOutcome) -> ConfusionCounts:
    if outcome.truth_present and outcome.predicted_present:
        if outcome.normalized_match:
            return ConfusionCounts(true_positive=1)
        return ConfusionCounts(false_positive=1)
    if outcome.truth_present and not outcome.predicted_present:
        return ConfusionCounts(false_negative=1)
    if not outcome.truth_present and outcome.predicted_present:
        return ConfusionCounts(false_positive=1)
    return ConfusionCounts(true_negative=1)


def aggregate_line_items(results: list[LineItemDocResult]) -> LineItemAggregate:
    if not results:
        raise ValueError("no line-item results to aggregate")

    all_outcomes = [outcome for result in results for outcome in result.cell_outcomes]
    by_column: dict[str, list[FieldOutcome]] = {name: [] for name in CELL_NAMES}
    for outcome in all_outcomes:
        column = outcome.field_name.removeprefix("line_items.")
        by_column[column].append(outcome)

    confusion = ConfusionCounts()
    for outcome in all_outcomes:
        confusion = confusion + _confusion_for(outcome)

    matches = sum(1 for result in results if result.row_count_match)

    return LineItemAggregate(
        n_documents=len(results),
        documents_with_row_count_match=matches,
        row_count_match_rate=matches / len(results),
        total_spurious_rows=sum(result.spurious_row_count for result in results),
        cell_accuracy=(
            sum(o.normalized_match for o in all_outcomes) / len(all_outcomes)
            if all_outcomes
            else 0.0
        ),
        cell_accuracy_by_column={
            name: (sum(o.normalized_match for o in items) / len(items) if items else 0.0)
            for name, items in by_column.items()
        },
        confusion=confusion,
    )
