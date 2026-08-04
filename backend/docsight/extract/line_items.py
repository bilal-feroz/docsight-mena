"""Line-item table reconstruction.

Columns are located from the header row and rows from vertical grouping, then
each cell is the intersection. Reconstructing by *column geometry* rather than by
token order is what makes this work identically on RTL and LTR pages: the header
positions mirror, the algorithm does not change.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from rapidfuzz import fuzz

from docsight.extract.labels import COLUMN_LABELS
from docsight.extract.matching import join_tokens, tokens_confidence
from docsight.schemas.enums import ExtractionMethod
from docsight.schemas.geometry import BoundingBox
from docsight.schemas.invoice import ExtractedField, LineItem
from docsight.schemas.ocr import OcrLine, OcrPage, OcrToken
from docsight.text import normalize_for_matching, parse_decimal

COLUMN_MATCH_THRESHOLD = 80.0
MIN_COLUMNS_FOR_A_TABLE = 3


@dataclass(frozen=True)
class Column:
    key: str
    bbox: BoundingBox

    def claims(self, token: OcrToken, *, min_overlap: float = 0.30) -> bool:
        return token.bbox.horizontal_overlap_ratio(self.bbox) >= min_overlap


def find_header_row(page: OcrPage) -> tuple[OcrLine, list[Column]] | None:
    """Locate the table header and the horizontal extent of each column.

    A line qualifies when at least ``MIN_COLUMNS_FOR_A_TABLE`` distinct column
    headers match. Requiring several guards against a stray "Total" in the
    summary block being mistaken for a table header.
    """
    best: tuple[int, OcrLine, list[Column]] | None = None

    for line in page.lines:
        columns: list[Column] = []
        seen: set[str] = set()
        for token in line.tokens:
            candidate = normalize_for_matching(token.text)
            if not candidate:
                continue
            for key, spellings in COLUMN_LABELS.items():
                if key in seen:
                    continue
                score = max(fuzz.ratio(candidate, spelling) for spelling in spellings)
                if score >= COLUMN_MATCH_THRESHOLD:
                    columns.append(Column(key=key, bbox=token.bbox))
                    seen.add(key)
                    break

        if len(columns) >= MIN_COLUMNS_FOR_A_TABLE and (best is None or len(columns) > best[0]):
            best = (len(columns), line, columns)

    if best is None:
        return None
    return best[1], best[2]


def _widen(columns: list[Column], page: OcrPage) -> list[Column]:
    """Expand each header box sideways to the midpoint of its neighbours.

    Header text is narrower than the data beneath it — "Qty" over "12,450.00" —
    so matching on the header box alone would claim almost no cells.
    """
    ordered = sorted(columns, key=lambda column: column.bbox.center_x)
    widened: list[Column] = []

    for index, column in enumerate(ordered):
        left_neighbour = ordered[index - 1] if index > 0 else None
        right_neighbour = ordered[index + 1] if index + 1 < len(ordered) else None

        x0 = (
            0.0
            if left_neighbour is None
            else (left_neighbour.bbox.center_x + column.bbox.center_x) / 2
        )
        x1 = (
            float(page.width)
            if right_neighbour is None
            else (column.bbox.center_x + right_neighbour.bbox.center_x) / 2
        )

        widened.append(
            Column(
                key=column.key,
                bbox=BoundingBox(
                    x0=x0,
                    y0=column.bbox.y0,
                    x1=x1,
                    y1=column.bbox.y1,
                    page_width=page.width,
                    page_height=page.height,
                ),
            )
        )
    return widened


def _text_cell(tokens: list[OcrToken]) -> ExtractedField[str]:
    """A description cell."""
    if not tokens:
        return ExtractedField()
    raw = join_tokens(tokens)
    return ExtractedField(
        value=raw,
        normalized_value=raw,
        confidence=tokens_confidence(tokens),
        page_number=tokens[0].page_number,
        bbox=BoundingBox.merge([token.bbox for token in tokens]),
        extraction_method=ExtractionMethod.SPATIAL,
    )


def _numeric_cell(tokens: list[OcrToken]) -> ExtractedField[Decimal]:
    """A quantity or money cell."""
    if not tokens:
        return ExtractedField()

    raw = join_tokens(tokens)
    bbox = BoundingBox.merge([token.bbox for token in tokens])
    confidence = tokens_confidence(tokens)
    parsed = parse_decimal(raw)
    return ExtractedField(
        value=raw,
        normalized_value=parsed,
        confidence=confidence if parsed is not None else confidence * 0.5,
        page_number=tokens[0].page_number,
        bbox=bbox,
        extraction_method=ExtractionMethod.SPATIAL,
        notes=[] if parsed is not None else [f"could not parse a number from {raw!r}"],
    )


def extract_line_items(page: OcrPage, *, stop_below: float | None = None) -> list[LineItem]:
    """Reconstruct the line-item table.

    ``stop_below`` is the y coordinate of the totals block, if known; rows below
    it are summary lines, not items. Without that bound the subtotal/VAT/total
    rows get parsed as line items and the reconciliation check then fails on a
    document that was actually read correctly.
    """
    header = find_header_row(page)
    if header is None:
        return []

    header_line, raw_columns = header
    columns = _widen(raw_columns, page)
    numeric_keys = {"quantity", "unit_price", "tax", "total"}

    items: list[LineItem] = []
    for line in page.lines:
        if line.bbox.y0 <= header_line.bbox.y1:
            continue
        if stop_below is not None and line.bbox.y0 >= stop_below:
            break

        cells: dict[str, list[OcrToken]] = {column.key: [] for column in columns}
        for token in line.tokens:
            for column in columns:
                if column.claims(token):
                    cells[column.key].append(token)
                    break

        # A row needs a description and at least one number, otherwise it is a
        # rule, a note or a stray fragment.
        has_description = bool(cells.get("description"))
        numeric_cells = sum(1 for key in numeric_keys if cells.get(key))
        if not has_description or numeric_cells < 2:
            continue

        items.append(
            LineItem(
                row_index=len(items),
                description=_text_cell(cells.get("description", [])),
                quantity=_numeric_cell(cells.get("quantity", [])),
                unit_price=_numeric_cell(cells.get("unit_price", [])),
                tax=_numeric_cell(cells.get("tax", [])),
                total=_numeric_cell(cells.get("total", [])),
            )
        )

    return items
