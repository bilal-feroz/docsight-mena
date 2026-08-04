"""Confidence composition and human-review escalation.

Raw OCR confidence is **not calibrated** — measured on this stack, a perfectly
correct `TAX INVOICE` scored 0.651 while badly mangled Arabic scored 0.93
(docs/environment-report.md C3/C3b). Using it alone as a review threshold would
flag the wrong fields.

Arithmetic is the strongest independent signal available and it costs nothing:
a document where `subtotal + vat == total` is very likely read correctly, and one
where it does not has a misread number *somewhere*, regardless of what the
recogniser reported. So consistency raises confidence and inconsistency lowers
it, and the fields involved are flagged together.
"""

from __future__ import annotations

from decimal import Decimal

from docsight.schemas.invoice import ExtractedField, InvoiceDocument

# Multipliers applied when arithmetic checks pass or fail. Deliberately modest:
# they adjust ranking, they do not manufacture certainty.
ARITHMETIC_BONUS = 1.10
ARITHMETIC_PENALTY = 0.55
UNPARSED_PENALTY = 0.5

MONEY_FIELDS = ("subtotal", "vat_amount", "total_amount")


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def apply_arithmetic_checks(invoice: InvoiceDocument) -> InvoiceDocument:
    """Adjust money-field confidence using the totals identity.

    Leaves everything untouched when the identity cannot be evaluated: unknown
    is not the same as inconsistent, and penalising a partially-extracted
    document would punish it twice.
    """
    consistent = invoice.arithmetic_is_consistent
    if consistent is None:
        return invoice

    updates: dict[str, ExtractedField[Decimal]] = {}
    for name in MONEY_FIELDS:
        field: ExtractedField[Decimal] = getattr(invoice, name)
        multiplier = ARITHMETIC_BONUS if consistent else ARITHMETIC_PENALTY
        note = (
            "consistent with subtotal + vat = total"
            if consistent
            else "INCONSISTENT: subtotal + vat != total"
        )
        updates[name] = field.model_copy(
            update={
                "confidence": _clamp(field.confidence * multiplier),
                "notes": [*field.notes, note],
            }
        )

    return invoice.model_copy(update=updates)


def apply_line_item_checks(invoice: InvoiceDocument) -> InvoiceDocument:
    """Cross-check each row's ``quantity * unit_price`` against its total."""
    if not invoice.line_items:
        return invoice

    rows = []
    for item in invoice.line_items:
        computed = item.computed_total
        actual = item.total.normalized_value
        if computed is None or actual is None:
            rows.append(item)
            continue

        if abs(computed - actual) < Decimal("0.01"):
            rows.append(item)
            continue

        rows.append(
            item.model_copy(
                update={
                    "total": item.total.model_copy(
                        update={
                            "confidence": _clamp(item.total.confidence * ARITHMETIC_PENALTY),
                            "notes": [
                                *item.total.notes,
                                f"quantity x unit_price = {computed}, but total reads {actual}",
                            ],
                        }
                    )
                }
            )
        )

    return invoice.model_copy(update={"line_items": rows})


def flag_for_review(invoice: InvoiceDocument, *, threshold: float) -> InvoiceDocument:
    """Mark every field below ``threshold`` as needing human review.

    A field that is present but unparsed is always flagged regardless of score:
    a value the system could not turn into a number or date is definitionally
    unusable downstream, however confidently it was read.
    """
    updates: dict[str, object] = {}

    for name, field in invoice.scalar_fields().items():
        unusable = field.is_present and field.normalized_value is None
        needs_review = field.confidence < threshold or unusable or not field.is_present
        if needs_review != field.needs_review:
            updates[name] = field.model_copy(update={"needs_review": needs_review})

    rows = []
    for item in invoice.line_items:
        cell_updates: dict[str, object] = {}
        for key, cell in item.fields.items():
            unusable = cell.is_present and cell.normalized_value is None
            needs_review = cell.confidence < threshold or unusable
            if needs_review != cell.needs_review:
                cell_updates[key] = cell.model_copy(update={"needs_review": needs_review})
        rows.append(item.model_copy(update=cell_updates) if cell_updates else item)

    if rows:
        updates["line_items"] = rows
    return invoice.model_copy(update=updates) if updates else invoice


def score_document(invoice: InvoiceDocument, *, threshold: float) -> InvoiceDocument:
    """Run the full confidence pass: arithmetic, rows, then review flagging."""
    scored = apply_arithmetic_checks(invoice)
    scored = apply_line_item_checks(scored)
    return flag_for_review(scored, threshold=threshold)
