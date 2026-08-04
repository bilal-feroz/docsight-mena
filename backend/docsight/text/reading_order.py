"""Assemble OCR tokens into lines in logical reading order.

OCR returns a bag of positioned tokens. Turning that into text means answering
two questions, and the second is where Arabic systems usually break:

1. **Which tokens share a line?** Decided by vertical overlap, which is
   script-agnostic and therefore works unchanged for RTL and LTR.

2. **In what order do they read?** This is the inverse of the bidi layout the
   generator performs. Sorting left-to-right is correct for English and produces
   reversed nonsense for Arabic; sorting right-to-left fixes Arabic and reverses
   any embedded Latin phrase. Both are wrong on a bilingual invoice, which is
   the document this project exists to handle.
"""

from __future__ import annotations

from docsight.schemas.enums import Script, TextDirection
from docsight.schemas.ocr import OcrLine, OcrPage, OcrToken

# Fraction of the shorter token's height that must overlap for two tokens to be
# considered part of the same line.
DEFAULT_LINE_OVERLAP = 0.4


def _is_rtl_token(token: OcrToken) -> bool:
    return token.script == Script.ARAB


def group_into_lines(
    tokens: list[OcrToken], *, overlap_threshold: float = DEFAULT_LINE_OVERLAP
) -> list[list[OcrToken]]:
    """Group tokens into visual lines by vertical overlap.

    Tokens are swept top-to-bottom and appended to the current line while they
    still overlap it vertically. Using overlap rather than a fixed y-tolerance
    keeps this correct when a line mixes font sizes — a large heading number
    beside small label text, for example.
    """
    if not tokens:
        return []

    ordered = sorted(tokens, key=lambda token: (token.bbox.y0, token.bbox.x0))
    lines: list[list[OcrToken]] = [[ordered[0]]]

    for token in ordered[1:]:
        current = lines[-1]
        # Compare against the most recently added token rather than the whole
        # line box: a long line can drift vertically, and the union box grows
        # tall enough to swallow the next line.
        if current[-1].bbox.vertical_overlap_ratio(token.bbox) >= overlap_threshold:
            current.append(token)
        else:
            lines.append([token])

    return lines


def page_direction(tokens: list[OcrToken]) -> TextDirection:
    """Dominant direction of a whole page, by Arabic vs Latin character count."""
    arabic = sum(_arabic_chars(token.text) for token in tokens)
    latin = sum(_latin_chars(token.text) for token in tokens)
    return TextDirection.RTL if arabic > latin else TextDirection.LTR


def _arabic_chars(text: str) -> int:
    return sum(1 for char in text if 0x0600 <= ord(char) <= 0x06FF)


def _latin_chars(text: str) -> int:
    return sum(1 for char in text if char.isascii() and char.isalpha())


def line_direction(
    tokens: list[OcrToken], *, default: TextDirection = TextDirection.LTR
) -> TextDirection:
    """Dominant direction of one line.

    Counts **characters**, not tokens, and falls back to the page's direction on
    a tie. Both details matter on a bilingual line: ``PO Number / رقم أمر
    الشراء: PO-2026-5168`` has three Arabic tokens and three Latin-ish tokens,
    so a token count ties and silently picks left-to-right — which then
    scrambles the whole line's reading order and loses the field.

    Digits are ignored throughout: they are directionally neutral, and counting
    them would make an Arabic totals line look Latin.
    """
    arabic = sum(_arabic_chars(token.text) for token in tokens)
    latin = sum(_latin_chars(token.text) for token in tokens)
    if arabic == latin:
        return default
    return TextDirection.RTL if arabic > latin else TextDirection.LTR


def _maximal_runs(tokens: list[OcrToken]) -> list[list[OcrToken]]:
    """Split into maximal runs of the same directionality."""
    runs: list[list[OcrToken]] = []
    for token in tokens:
        rtl = _is_rtl_token(token)
        if runs and _is_rtl_token(runs[-1][0]) == rtl:
            runs[-1].append(token)
        else:
            runs.append([token])
    return runs


def to_logical_order(tokens: list[OcrToken], direction: TextDirection) -> list[OcrToken]:
    """Reorder one line's tokens from visual position into logical order.

    Exactly inverts the layout the generator performs:

    * **LTR line** — visual order already is logical order, except that an
      embedded Arabic phrase runs right-to-left on the page, so each maximal
      Arabic run is reversed.
    * **RTL line** — reverse the whole line to put runs in logical order, then
      reverse each maximal Latin run back, because Latin words were rendered
      left-to-right within their run.

    Getting this wrong yields text that is individually-correct tokens in the
    wrong sequence — plausible-looking and silently useless for extraction.
    """
    visual = sorted(tokens, key=lambda token: token.bbox.x0)

    if direction == TextDirection.LTR:
        sequence = visual
        flip_rtl_runs = True
    else:
        sequence = list(reversed(visual))
        flip_rtl_runs = False

    result: list[OcrToken] = []
    for run in _maximal_runs(sequence):
        run_is_rtl = _is_rtl_token(run[0])
        result.extend(list(reversed(run)) if run_is_rtl == flip_rtl_runs else run)
    return result


def assemble_lines(page: OcrPage, *, overlap_threshold: float = DEFAULT_LINE_OVERLAP) -> OcrPage:
    """Return a copy of ``page`` with ``lines`` populated in reading order."""
    lines: list[OcrLine] = []
    default = page_direction(page.tokens)

    for group in group_into_lines(page.tokens, overlap_threshold=overlap_threshold):
        direction = line_direction(group, default=default)
        lines.append(
            OcrLine(
                tokens=to_logical_order(group, direction),
                direction=direction,
                page_number=page.page_number,
            )
        )

    return page.model_copy(update={"lines": lines})
