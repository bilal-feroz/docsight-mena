"""Arabic text shaping and word-level layout.

Pillow's Windows wheel ships without RAQM, so there is no native complex-script
shaping and no bidi (verified — docs/environment-report.md C1, ADR-0006). Arabic
must be shaped in Python before it reaches the renderer.

The approach here is **per-word shaping with manual layout**, not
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
lam-alef collapses two codepoints into one ligature — so any attempt to recover
character offsets from a shaped line is wrong for a large fraction of real
Arabic. Here no back-mapping is ever needed: the box is computed at the moment
the word is placed.

.. warning::

   **Shaping is not reversible by normalization.** NFKC folds Presentation Forms
   back to base letters but does *not* undo the bidi reordering, so
   ``fold_presentation_forms(shape_word(s)) == s[::-1]`` — verified, not
   assumed. The result is valid Arabic codepoints in reversed order: it looks
   plausible and is entirely wrong.

   Therefore an OCR provider that returns visual-order text cannot be repaired
   downstream. Returning logical order is part of the ``OcrProvider`` contract
   and each adapter is responsible for it. EasyOCR was verified to satisfy this
   already (docs/environment-report.md C3).
"""

from __future__ import annotations

from dataclasses import dataclass

import arabic_reshaper
from bidi.algorithm import get_display
from PIL import ImageDraw, ImageFont

from docsight.schemas.enums import Script, TextDirection
from docsight.text import detect_script


@dataclass(frozen=True)
class PlacedWord:
    """One word, positioned on the page.

    ``text`` is the logical-order original and is what ground truth records.
    ``shaped`` is the visual-order render form and exists only to produce pixels.
    """

    text: str
    shaped: str
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0


def shape_word(word: str) -> str:
    """Convert one logical-order word to visual-order render form.

    Applies contextual Arabic letterforms then the bidi algorithm. Latin text
    passes through unchanged, so this is safe to call on every word regardless
    of script.
    """
    # arabic_reshaper and python-bidi are untyped; bind explicitly so the Any
    # does not propagate into callers.
    visual: str = get_display(arabic_reshaper.reshape(word))
    return visual


def shape_text(text: str) -> str:
    """Shape a whole string.

    For rendering single-line runs only. Word boxes must come from
    :func:`layout_words`, never from measuring substrings of this result.
    """
    visual: str = get_display(arabic_reshaper.reshape(text))
    return visual


def measure(font: ImageFont.FreeTypeFont, shaped: str) -> float:
    """Advance width of already-shaped text, in pixels."""
    return font.getlength(shaped)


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
    font: ImageFont.FreeTypeFont,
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

    Boxes are tight ink extents from ``font.getbbox``, not full line boxes, so
    they resemble what an OCR detector would return. Whitespace-only words are
    skipped since they have no ink to bound.
    """
    if not words:
        return []

    spacing = font.getlength(" ") if word_spacing is None else word_spacing
    placed: list[PlacedWord] = []
    cursor = anchor_x

    for run_direction, run_words in segment_runs(words, direction):
        shaped = [shape_word(word) for word in run_words]
        widths = [measure(font, form) for form in shaped]
        run_width_total = sum(widths) + spacing * (len(run_words) - 1)

        run_left = cursor - run_width_total if direction == TextDirection.RTL else cursor

        # Within the run, walk words in the run's own direction.
        inner = run_left + run_width_total if run_direction == TextDirection.RTL else run_left
        for word, form, advance in zip(run_words, shaped, widths, strict=True):
            draw_x = inner - advance if run_direction == TextDirection.RTL else inner
            if word.strip():
                ink = font.getbbox(form)
                placed.append(
                    PlacedWord(
                        text=word,
                        shaped=form,
                        x0=draw_x + ink[0],
                        y0=top_y + ink[1],
                        x1=draw_x + ink[2],
                        y1=top_y + ink[3],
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
    draw: ImageDraw.ImageDraw,
    placed: list[PlacedWord],
    font: ImageFont.FreeTypeFont,
    *,
    top_y: float,
    fill: int | tuple[int, int, int] = 0,
) -> None:
    """Render placed words.

    Draws at each word's own origin, recovered from the stored ink offset, so
    the pixels land exactly inside the recorded box.
    """
    for word in placed:
        ink = font.getbbox(word.shaped)
        draw.text((word.x0 - ink[0], top_y), word.shaped, font=font, fill=fill)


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


def text_width(text: str, font: ImageFont.FreeTypeFont) -> float:
    """Rendered width of a logical string, after shaping."""
    return measure(font, shape_text(text))


def run_width(
    text: str, font: ImageFont.FreeTypeFont, *, word_spacing: float | None = None
) -> float:
    """Width a string will actually occupy once laid out by :func:`layout_words`.

    Differs from :func:`text_width`, which shapes the string as a single run.
    Layout shapes each word separately and inserts explicit spacing, so the two
    can disagree by a pixel or two. Positioning must use this one, or labels and
    values drift apart and eventually overlap.
    """
    words = [word for word in text.split() if word]
    if not words:
        return 0.0
    spacing = font.getlength(" ") if word_spacing is None else word_spacing
    total = sum(measure(font, shape_word(word)) for word in words)
    return total + spacing * (len(words) - 1)
