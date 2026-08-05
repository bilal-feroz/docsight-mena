"""A small layout surface that records exact ground truth as it draws.

Every piece of text drawn through this class yields its per-word boxes, which
become both the field evidence and the token layer replayed by the ``oracle``
OCR provider. Ground truth is produced *by construction* rather than recovered
afterwards, which is what makes it exact.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from docsight.schemas.enums import Script, TextDirection
from docsight.schemas.geometry import BoundingBox
from docsight.schemas.ocr import OcrToken
from docsight.text import detect_script, normalize_text
from synthetic.glyphs import GlyphFont
from synthetic.shaping import PlacedWord, draw_words, layout_words


@dataclass
class TextRun:
    """One drawn line of text and the boxes of its words."""

    text: str
    words: list[PlacedWord] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not self.words

    def bbox(self, page_width: int, page_height: int) -> BoundingBox | None:
        """Box enclosing the whole run, or ``None`` when nothing was drawn."""
        if not self.words:
            return None
        return BoundingBox(
            x0=max(0.0, min(word.x0 for word in self.words)),
            y0=max(0.0, min(word.y0 for word in self.words)),
            x1=min(float(page_width), max(word.x1 for word in self.words)),
            y1=min(float(page_height), max(word.y1 for word in self.words)),
            page_width=page_width,
            page_height=page_height,
        )


class Canvas:
    """A single page under construction."""

    def __init__(self, width: int, height: int, *, background: int = 255) -> None:
        self.width = width
        self.height = height
        # The page is a writable numpy buffer rather than a PIL image: glyph
        # blitting composites into it directly, and `np.asarray` of a PIL image
        # is read-only. Rules and shading are plain rectangle fills, so nothing
        # needs ImageDraw and the page has exactly one representation.
        self.pixels = np.full((height, width), background, dtype=np.uint8)
        self.runs: list[TextRun] = []

    @property
    def image(self) -> Image.Image:
        """The page so far, as a greyscale image."""
        return Image.fromarray(self.pixels, mode="L")

    # -- drawing -----------------------------------------------------------

    def text(
        self,
        content: str,
        *,
        x: float,
        y: float,
        font: GlyphFont,
        direction: TextDirection = TextDirection.LTR,
        fill: int = 0,
    ) -> TextRun:
        """Draw one line of text.

        ``x`` is the line's starting edge: the **left** edge for LTR and the
        **right** edge for RTL, matching how each script is laid out.
        """
        words = [word for word in content.split() if word]
        placed = layout_words(words, font, anchor_x=x, top_y=y, direction=direction)
        draw_words(self.pixels, placed, font, top_y=y, fill=fill)

        run = TextRun(text=content, words=placed)
        self.runs.append(run)
        return run

    def rule(self, *, y: float, x0: float, x1: float, fill: int = 160, width: int = 2) -> None:
        """Draw a horizontal rule. Rules carry no ground truth."""
        top = round(y) - width // 2
        self._fill_rect(round(x0), top, round(x1), top + width, fill)

    def box(self, *, x0: float, y0: float, x1: float, y1: float, fill: int = 235) -> None:
        """Fill a rectangle, used for table header shading.

        Inclusive of both corners, matching the ``ImageDraw.rectangle`` this
        replaced, so table shading keeps its exact previous extent.
        """
        self._fill_rect(round(x0), round(y0), round(x1) + 1, round(y1) + 1, fill)

    def _fill_rect(self, x0: int, y0: int, x1: int, y1: int, fill: int) -> None:
        """Fill a half-open rectangle, clipped to the page."""
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(self.width, x1), min(self.height, y1)
        if x1 > x0 and y1 > y0:
            self.pixels[y0:y1, x0:x1] = fill

    # -- ground truth ------------------------------------------------------

    def tokens(self, page_number: int = 1) -> list[OcrToken]:
        """Every drawn word as a perfect OCR token.

        Confidence is 1.0 because this is ground truth, not a prediction. Text
        is the **logical-order** original, never the shaped render form.
        """
        tokens: list[OcrToken] = []
        for run in self.runs:
            for word in run.words:
                bbox = self._clamp(word)
                if bbox is None:
                    continue
                tokens.append(
                    OcrToken(
                        text=word.text,
                        normalized_text=normalize_text(word.text),
                        confidence=1.0,
                        bbox=bbox,
                        page_number=page_number,
                        script=detect_script(word.text),
                    )
                )
        return tokens

    def _clamp(self, word: PlacedWord) -> BoundingBox | None:
        """Clip a word box to the page, discarding anything fully outside.

        A word that lands off-page is a layout bug, but it must not be able to
        raise from deep inside the renderer — the generator drops it and the
        overflow tests catch it instead.
        """
        x0 = max(0.0, word.x0)
        y0 = max(0.0, word.y0)
        x1 = min(float(self.width), word.x1)
        y1 = min(float(self.height), word.y1)
        if x1 <= x0 or y1 <= y0:
            return None
        return BoundingBox(
            x0=x0, y0=y0, x1=x1, y1=y1, page_width=self.width, page_height=self.height
        )

    def bbox_of(self, run: TextRun) -> BoundingBox | None:
        return run.bbox(self.width, self.height)

    def to_rgb(self) -> Image.Image:
        return self.image.convert("RGB")


def script_direction(text: str) -> TextDirection:
    """Reading direction implied by a string's dominant script."""
    return TextDirection.RTL if detect_script(text) == Script.ARAB else TextDirection.LTR
