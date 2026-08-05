"""Word-level layout over glyph-shaped text.

Shaping itself lives in :mod:`synthetic.glyphs`, which turns logical Unicode
into positioned glyph IDs via HarfBuzz and rasterises them via FreeType. This
module owns the layer above: where each *word* goes on a line.

The approach is **per-word shaping with manual layout**, not
shape-the-whole-line-and-map-back:

1. Split the *logical* string into words.
2. Shape each word independently.
3. Measure each shaped word's advance width.
4. Place words along the line — right-to-left for RTL, left-to-right for LTR.
5. Record each box against the *logical* word.

This is linguistically correct because Arabic letters join only *within* a word;
a space always breaks the join, so shaping words separately produces identical
glyphs to shaping the whole run.

It is also what makes ground truth exact. Shaping is not length-preserving —
lam-alef collapses two codepoints into one glyph — so any attempt to recover
character offsets from shaped output is wrong for a large fraction of real
Arabic. Here no back-mapping is ever needed: the box is computed at the moment
the word is placed.

.. note::

   Two levels of directionality, kept apart on purpose. **Within** a word,
   HarfBuzz decides glyph order and emits visual order for RTL. **Between**
   words, :func:`segment_runs` and :func:`layout_words` place same-direction
   runs, which is what keeps ``TAX INVOICE`` reading left-to-right inside an
   Arabic line. The first is shaping; the second is layout.

.. warning::

   Ground truth is always the **logical** string. The old pipeline shaped into
   Arabic Presentation Forms, and folding those back with NFKC yields valid
   Arabic codepoints in *reversed* order — plausible-looking and entirely wrong.
   That is why an OCR provider returning visual order cannot be repaired
   downstream, and why returning logical order is part of the ``OcrProvider``
   contract (ADR-0006). Presentation Forms no longer appear anywhere in
   rendering, but the contract reasoning is unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from docsight.schemas.enums import Script, TextDirection
from docsight.text import detect_script
from synthetic.glyphs import GlyphFont, ShapedRun


@dataclass(frozen=True)
class PlacedWord:
    """One word, positioned on the page.

    ``text`` is the logical-order original and is what ground truth records.
    ``run`` is the shaped glyph sequence and exists only to produce pixels.
    """

    text: str
    run: ShapedRun
    x0: float
    y0: float
    x1: float
    y1: float
    draw_x: float
    """Pen origin the run was laid out at, kept so drawing needs no re-measure."""

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0


def shape_word(word: str, font: GlyphFont) -> ShapedRun:
    """Shape one logical-order word into positioned glyphs.

    Latin, Arabic and mixed text all go through the same call: HarfBuzz infers
    script and direction from the text itself.
    """
    return font.shape(word)


def measure(font: GlyphFont, word: str) -> float:
    """Advance width of a word, in pixels."""
    return font.advance(word)


def word_direction(word: str) -> TextDirection | None:
    """Direction a word imposes, or ``None`` when it is directionally neutral.

    Digits and punctuation are neutral: they take the direction of whatever they
    sit next to, which is what the Unicode bidi algorithm does and what makes
    ``PO-2026-5168`` stay intact inside an Arabic line.
    """
    script = detect_script(word)
    if script == Script.ARAB:
        return TextDirection.RTL
    if script == Script.LATN or script == Script.MIXED:
        return TextDirection.LTR
    return None


def segment_runs(
    words: list[str], paragraph: TextDirection
) -> list[tuple[TextDirection, list[str]]]:
    """Split a line into maximal same-direction runs.

    This is the part a naive right-to-left layout gets wrong. Inside an Arabic
    paragraph, an embedded Latin phrase must read **left-to-right as a unit**
    while the phrase itself is positioned right-to-left relative to the Arabic
    around it. Placing every word in paragraph direction instead renders
    "TAX INVOICE" as "INVOICE TAX" — correct per word, wrong as a phrase.

    Neutral words attach to the run in progress, falling back to the paragraph
    direction at the start of a line.
    """
    runs: list[tuple[TextDirection, list[str]]] = []
    current: list[str] = []
    current_direction: TextDirection | None = None

    for word in words:
        direction = word_direction(word)
        if direction is None:
            if current:
                current.append(word)
            else:
                current = [word]
                current_direction = paragraph
            continue
        if current_direction is None or direction == current_direction:
            current_direction = direction
            current.append(word)
        else:
            runs.append((current_direction, current))
            current = [word]
            current_direction = direction

    if current:
        runs.append((current_direction or paragraph, current))
    return runs


def layout_words(
    words: list[str],
    font: GlyphFont,
    *,
    anchor_x: float,
    top_y: float,
    direction: TextDirection,
    word_spacing: float | None = None,
) -> list[PlacedWord]:
    """Place words along one line and return their exact boxes.

    ``anchor_x`` is the line's starting edge: the **left** edge for LTR and the
    **right** edge for RTL. ``direction`` is the *paragraph* direction; embedded
    runs of the opposite script are laid out in their own direction (see
    :func:`segment_runs`).

    Results are returned in **logical order**, matching ``words``, so ground
    truth maps straight back onto the input regardless of visual placement.

    Boxes are tight ink extents measured from the rasterised glyphs, not full
    line boxes, so they resemble what an OCR detector would return.
    Whitespace-only words and words that produce no ink are skipped, since there
    is nothing to bound.
    """
    if not words:
        return []

    spacing = font.space_advance if word_spacing is None else word_spacing
    placed: list[PlacedWord] = []
    cursor = anchor_x

    for run_direction, run_words in segment_runs(words, direction):
        shaped = [shape_word(word, font) for word in run_words]
        widths = [run.advance for run in shaped]
        run_width_total = sum(widths) + spacing * (len(run_words) - 1)

        run_left = cursor - run_width_total if direction == TextDirection.RTL else cursor

        # Within the run, walk words in the run's own direction.
        inner = run_left + run_width_total if run_direction == TextDirection.RTL else run_left
        for word, run, advance in zip(run_words, shaped, widths, strict=True):
            draw_x = inner - advance if run_direction == TextDirection.RTL else inner
            if word.strip() and run.has_ink:
                ink = run.ink
                placed.append(
                    PlacedWord(
                        text=word,
                        run=run,
                        x0=draw_x + ink[0],
                        y0=top_y + ink[1],
                        x1=draw_x + ink[2],
                        y1=top_y + ink[3],
                        draw_x=draw_x,
                    )
                )
            inner = (
                draw_x - spacing
                if run_direction == TextDirection.RTL
                else draw_x + advance + spacing
            )

        cursor = (
            run_left - spacing
            if direction == TextDirection.RTL
            else run_left + run_width_total + spacing
        )

    return placed


def draw_words(
    pixels: np.ndarray,
    placed: list[PlacedWord],
    font: GlyphFont,
    *,
    top_y: float,
    fill: int = 0,
) -> None:
    """Render placed words.

    Draws at each word's recorded pen origin, so the pixels land exactly inside
    the recorded box — the boxes were computed from these same glyph bitmaps.
    """
    for word in placed:
        font.draw(pixels, word.run, origin_x=word.draw_x, top_y=top_y, fill=fill)


def line_extent(placed: list[PlacedWord]) -> tuple[float, float, float, float]:
    """Bounding box enclosing every placed word. Raises on an empty line."""
    if not placed:
        raise ValueError("cannot compute the extent of an empty line")
    return (
        min(word.x0 for word in placed),
        min(word.y0 for word in placed),
        max(word.x1 for word in placed),
        max(word.y1 for word in placed),
    )


def text_width(text: str, font: GlyphFont) -> float:
    """Rendered width of a logical string, shaped as a single run."""
    return font.advance(text)


def run_width(text: str, font: GlyphFont, *, word_spacing: float | None = None) -> float:
    """Width a string will actually occupy once laid out by :func:`layout_words`.

    Differs from :func:`text_width`, which shapes the string as a single run.
    Layout shapes each word separately and inserts explicit spacing, so the two
    can disagree by a pixel or two. Positioning must use this one, or labels and
    values drift apart and eventually overlap.
    """
    words = [word for word in text.split() if word]
    if not words:
        return 0.0
    spacing = font.space_advance if word_spacing is None else word_spacing
    total = sum(font.advance(word) for word in words)
    return total + spacing * (len(words) - 1)
