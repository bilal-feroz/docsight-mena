"""Page geometry for the invoice templates.

Positions are declared once in left-to-right coordinates and mirrored for
right-to-left pages. Mirroring rather than maintaining two coordinate tables is
what keeps the Arabic and English layouts genuinely comparable — an accuracy
difference between them then reflects the script, not an accidentally different
design.
"""

from __future__ import annotations

from dataclasses import dataclass

# A4 at 150 DPI. 150 was measured as both faster and more accurate than 200 for
# this OCR stack — docs/environment-report.md C2.
PAGE_WIDTH = 1240
PAGE_HEIGHT = 1754

MARGIN = 70
CONTENT_RIGHT = PAGE_WIDTH - MARGIN

TITLE_SIZE = 44
HEADING_SIZE = 26
BODY_SIZE = 22
SMALL_SIZE = 19

TITLE_Y = 60
VENDOR_Y = 150
META_Y = 150
LINE_STEP = 38
BILL_TO_Y = 330
TABLE_TOP = 440
ROW_HEIGHT = 46
TOTALS_GAP = 40


@dataclass(frozen=True)
class Column:
    """A table column, in left-to-right page coordinates."""

    key: str
    left: float
    right: float
    numeric: bool

    def mirrored(self, page_width: int = PAGE_WIDTH) -> Column:
        return Column(
            key=self.key,
            left=page_width - self.right,
            right=page_width - self.left,
            numeric=self.numeric,
        )


# Declared for LTR; mirrored wholesale for RTL pages.
COLUMNS: tuple[Column, ...] = (
    Column("description", MARGIN, 600, numeric=False),
    Column("quantity", 620, 706, numeric=True),
    Column("unit_price", 726, 892, numeric=True),
    Column("tax", 912, 1032, numeric=True),
    Column("total", 1052, CONTENT_RIGHT, numeric=True),
)


def columns_for(*, rtl: bool) -> tuple[Column, ...]:
    """Columns in page coordinates for the requested direction."""
    if not rtl:
        return COLUMNS
    return tuple(column.mirrored() for column in COLUMNS)


def leading_x(*, rtl: bool) -> float:
    """Starting edge of a line of body text."""
    return CONTENT_RIGHT if rtl else MARGIN


def trailing_x(*, rtl: bool) -> float:
    """Opposite edge — where the secondary block (invoice metadata) sits."""
    return MARGIN if rtl else CONTENT_RIGHT
