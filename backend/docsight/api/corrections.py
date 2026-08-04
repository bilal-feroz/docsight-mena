"""Applying reviewer corrections to an extracted invoice.

A correction never overwrites the model's prediction. It is written to
``human_corrected_value``, leaving ``value`` intact, so the record always shows
both what the system read and what a human said it should be. That pairing is
what makes the correction history usable as a quality signal later.
"""

from __future__ import annotations

import re
from typing import Any

from docsight.schemas.invoice import InvoiceDocument

_LINE_ITEM_PATH = re.compile(r"^line_items\.(\d+)\.(\w+)$")
_SCALAR_PATH = re.compile(r"^\w+$")


class UnknownFieldError(ValueError):
    """The correction targets a field that does not exist."""


def _scalar_field_names(invoice: InvoiceDocument) -> set[str]:
    return set(invoice.scalar_fields().keys())


def apply_correction(
    invoice: InvoiceDocument, *, field_path: str, value: str | None
) -> tuple[InvoiceDocument, str | None]:
    """Apply one correction, returning the new invoice and the previous value.

    Raises :class:`UnknownFieldError` for a path that does not resolve. Silently
    ignoring an unknown path would let a typo look like a successful save and
    leave the reviewer believing a wrong value had been fixed.
    """
    line_item_match = _LINE_ITEM_PATH.match(field_path)
    if line_item_match:
        return _apply_to_line_item(
            invoice,
            row_index=int(line_item_match.group(1)),
            cell=line_item_match.group(2),
            value=value,
        )

    if not _SCALAR_PATH.match(field_path):
        raise UnknownFieldError(f"unrecognised field path: {field_path!r}")
    if field_path not in _scalar_field_names(invoice):
        raise UnknownFieldError(f"unknown field: {field_path!r}")

    field = getattr(invoice, field_path)
    previous = field.human_corrected_value if field.is_corrected else field.value
    updated = field.model_copy(
        update={
            "human_corrected_value": value,
            # A human has adjudicated this field, so it no longer needs review
            # regardless of what the model's confidence was.
            "needs_review": False,
            "notes": [*field.notes, "corrected by reviewer"],
        }
    )
    return invoice.model_copy(update={field_path: updated}), previous


def _apply_to_line_item(
    invoice: InvoiceDocument, *, row_index: int, cell: str, value: str | None
) -> tuple[InvoiceDocument, str | None]:
    if row_index < 0 or row_index >= len(invoice.line_items):
        raise UnknownFieldError(f"line item {row_index} does not exist")

    item = invoice.line_items[row_index]
    if cell not in item.fields:
        raise UnknownFieldError(f"unknown line-item cell: {cell!r}")

    field = item.fields[cell]
    previous = field.human_corrected_value if field.is_corrected else field.value
    updated_cell = field.model_copy(
        update={
            "human_corrected_value": value,
            "needs_review": False,
            "notes": [*field.notes, "corrected by reviewer"],
        }
    )

    rows = list(invoice.line_items)
    rows[row_index] = item.model_copy(update={cell: updated_cell})
    return invoice.model_copy(update={"line_items": rows}), previous


def export_payload(invoice: InvoiceDocument) -> dict[str, Any]:
    """Serialise an invoice for export, with corrections resolved.

    Each field gains an ``effective_value`` — the human correction when present,
    otherwise the extracted value — so a consumer never has to reimplement the
    precedence rule and get it wrong.
    """
    payload: dict[str, Any] = invoice.model_dump(mode="json")

    for name, field in invoice.scalar_fields().items():
        payload[name]["effective_value"] = field.effective_value

    for index, item in enumerate(invoice.line_items):
        for key, cell in item.fields.items():
            payload["line_items"][index][key]["effective_value"] = cell.effective_value

    return payload
