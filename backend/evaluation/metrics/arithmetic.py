"""Arithmetic consistency.

Reuses :attr:`InvoiceDocument.arithmetic_is_consistent` directly rather than
reimplementing the ``subtotal + vat == total`` check. The property already
distinguishes "inconsistent" from "unknown" (missing inputs) — collapsing that
distinction here would misreport documents with a missing subtotal as
arithmetic failures they never actually were.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ArithmeticAggregate:
    n_documents: int
    consistent: int
    inconsistent: int
    unknown: int
    """Missing subtotal, VAT or total, so consistency could not be evaluated."""
    consistency_rate: float | None
    """``consistent / (consistent + inconsistent)``. ``None`` when every
    document was unknown — there is nothing to rate."""


def aggregate_arithmetic(flags: list[bool | None]) -> ArithmeticAggregate:
    if not flags:
        raise ValueError("no arithmetic flags to aggregate")

    consistent = sum(1 for flag in flags if flag is True)
    inconsistent = sum(1 for flag in flags if flag is False)
    unknown = sum(1 for flag in flags if flag is None)
    evaluable = consistent + inconsistent

    return ArithmeticAggregate(
        n_documents=len(flags),
        consistent=consistent,
        inconsistent=inconsistent,
        unknown=unknown,
        consistency_rate=(consistent / evaluable) if evaluable else None,
    )
