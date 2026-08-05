"""Glyph-level text shaping and rasterisation.

The generator's rendering primitive. Replaces the Presentation Forms pipeline
described and then invalidated in ADR-0006 — see `docs/arabic-rendering-fix.md`
for the full argument.

Two libraries, each doing the one thing it is for:

* **HarfBuzz** (`uharfbuzz`) answers *which glyphs, where*. It reads the font's
  real `cmap`, `GSUB` and `GPOS` tables, so contextual Arabic forms, ligatures
  and mark attachment come from the font itself rather than from a codepoint
  table that the font may not encode.
* **FreeType** (`freetype-py`) answers *what those glyphs look like*, producing
  an 8-bit antialiased bitmap per glyph ID.

Nothing in between is a Unicode string. That is the point: the old pipeline
depended on the deprecated Presentation Forms block being present in `cmap`, and
Scheherazade New encodes 1 of the 144 codepoints it used. A glyph ID cannot be
missing from the font that produced it.

Pillow still owns the image surface, rules, shading and I/O. Only glyph drawing
moved.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import freetype
import numpy as np
import uharfbuzz as hb

# Text used to prove a font can actually render Arabic. Deliberately ordinary
# invoice vocabulary rather than an exotic string: the question is whether the
# corpus will render, not whether the font is exhaustive.
ARABIC_PROBE = "فاتورة ضريبية"

# HarfBuzz and FreeType both work in 26.6 fixed point.
_FIXED = 64.0


class FontCoverageError(RuntimeError):
    """A font cannot render text the corpus needs.

    Raised rather than falling back to another typeface. A silent substitution
    would change what the benchmark measures without saying so, which is a
    milder version of the defect this module exists to fix.
    """


@dataclass(frozen=True)
class PositionedGlyph:
    """One glyph, placed relative to the start of its run.

    ``gid`` is an index into the font that shaped it, not a codepoint. ``x`` and
    ``y`` are pixel offsets from the run origin; ``y`` is non-zero only for
    attached marks.
    """

    gid: int
    x: float
    y: float


@dataclass(frozen=True)
class ShapedRun:
    """A shaped piece of text: its glyphs, its advance, and its ink extent.

    ``ink`` is ``(x0, y0, x1, y1)`` relative to the run origin, where the origin
    sits on the **ascender line** — the same convention Pillow's default ``la``
    anchor uses, so existing call sites' y coordinates keep their meaning. It is
    ``(0, 0, 0, 0)`` for text with no ink, such as a space.
    """

    glyphs: tuple[PositionedGlyph, ...]
    advance: float
    ink: tuple[float, float, float, float]

    @property
    def has_ink(self) -> bool:
        return self.ink[2] > self.ink[0] and self.ink[3] > self.ink[1]


class GlyphFont:
    """One font at one size, able to shape text and draw it.

    Instances are cheap to hold and expensive to build, so the generator builds
    four (title, heading, body, small) per document and keeps them. Shaping is
    memoised per instance; rasterised glyph bitmaps are memoised too, since an
    invoice repeats the same glyphs hundreds of times.
    """

    def __init__(self, path: Path | str, size: int) -> None:
        self.path = Path(path)
        self.size = size

        blob = hb.Blob.from_file_path(str(self.path))
        face = hb.Face(blob)
        self._hb_font = hb.Font(face)
        self._hb_font.scale = (size * int(_FIXED), size * int(_FIXED))
        hb.ot_font_set_funcs(self._hb_font)

        self._ft_face = freetype.Face(str(self.path))
        self._ft_face.set_pixel_sizes(0, size)

        # Pillow anchors text at the ascender line; keeping that convention means
        # no call site has to move its y coordinate.
        self.ascender = self._ft_face.size.ascender / _FIXED
        self.descender = self._ft_face.size.descender / _FIXED

        self._shape_cache: dict[str, ShapedRun] = {}
        self._glyph_cache: dict[int, tuple[np.ndarray, int, int]] = {}

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"GlyphFont({self.path.name!r}, size={self.size})"

    # -- shaping -----------------------------------------------------------

    def shape(self, text: str) -> ShapedRun:
        """Shape one piece of text into positioned glyphs.

        Direction and script are inferred by HarfBuzz from the text itself.
        For an RTL run HarfBuzz returns glyphs in **visual** order, and the pen
        advances in ``+x`` for both directions — its documented contract, and
        the reason this function needs no direction branch.
        """
        cached = self._shape_cache.get(text)
        if cached is not None:
            return cached
        shaped = self._shape_uncached(text)
        self._shape_cache[text] = shaped
        return shaped

    def _shape_uncached(self, text: str) -> ShapedRun:
        buffer = hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()
        hb.shape(self._hb_font, buffer)

        glyphs: list[PositionedGlyph] = []
        pen_x = 0.0
        pen_y = 0.0
        ink_x0 = ink_y0 = float("inf")
        ink_x1 = ink_y1 = float("-inf")

        for info, position in zip(buffer.glyph_infos, buffer.glyph_positions, strict=True):
            gid = info.codepoint
            draw_x = pen_x + position.x_offset / _FIXED
            draw_y = pen_y + position.y_offset / _FIXED
            glyphs.append(PositionedGlyph(gid=gid, x=draw_x, y=draw_y))

            bitmap, left, top = self._glyph_bitmap(gid)
            if bitmap.size:
                rows, cols = bitmap.shape
                x0 = draw_x + left
                # `top` is the distance from the baseline up to the bitmap's top
                # row, so the ink's y in ascender-relative space is
                # ascender - top.
                y0 = self.ascender - draw_y - top
                ink_x0 = min(ink_x0, x0)
                ink_y0 = min(ink_y0, y0)
                ink_x1 = max(ink_x1, x0 + cols)
                ink_y1 = max(ink_y1, y0 + rows)

            pen_x += position.x_advance / _FIXED
            pen_y += position.y_advance / _FIXED

        ink = (0.0, 0.0, 0.0, 0.0) if ink_x0 == float("inf") else (ink_x0, ink_y0, ink_x1, ink_y1)
        return ShapedRun(glyphs=tuple(glyphs), advance=pen_x, ink=ink)

    def advance(self, text: str) -> float:
        """Total advance width of ``text`` in pixels."""
        return self.shape(text).advance

    @property
    def space_advance(self) -> float:
        return self.advance(" ")

    def has_notdef(self, text: str) -> bool:
        """True when the font cannot supply a glyph for some part of ``text``.

        Glyph ID 0 is ``.notdef`` by definition in every OpenType font — the box
        that this whole change exists to eliminate.
        """
        return any(glyph.gid == 0 for glyph in self.shape(text).glyphs)

    # -- rasterisation -----------------------------------------------------

    def _glyph_bitmap(self, gid: int) -> tuple[np.ndarray, int, int]:
        """Rasterise one glyph, returning ``(coverage, bitmap_left, bitmap_top)``.

        ``coverage`` is an 8-bit alpha array; ``bitmap_left``/``bitmap_top``
        position it relative to the pen on the baseline, per FreeType's usual
        convention.
        """
        cached = self._glyph_cache.get(gid)
        if cached is not None:
            return cached

        self._ft_face.load_glyph(gid, freetype.FT_LOAD_RENDER)
        slot = self._ft_face.glyph
        bitmap = slot.bitmap
        rows, cols = bitmap.rows, bitmap.width

        if rows == 0 or cols == 0:
            coverage = np.zeros((0, 0), dtype=np.uint8)
        else:
            # `buffer` is a flat list of `pitch`-strided rows; slice to width
            # because FreeType pads rows to a multiple of 4 bytes.
            raw = np.array(bitmap.buffer, dtype=np.uint8).reshape(rows, bitmap.pitch)
            coverage = np.ascontiguousarray(raw[:, :cols])

        entry = (coverage, slot.bitmap_left, slot.bitmap_top)
        self._glyph_cache[gid] = entry
        return entry

    def draw(
        self,
        page: np.ndarray,
        run: ShapedRun,
        *,
        origin_x: float,
        top_y: float,
        fill: int = 0,
    ) -> None:
        """Blit a shaped run onto ``image``.

        ``page`` is a writable greyscale buffer. ``origin_x`` is the pen start
        and ``top_y`` the ascender line, so the
        baseline is ``top_y + ascender``. Pen positions are rounded to whole
        pixels: subpixel placement would make output depend on accumulated
        floating-point error, and determinism is worth more here than a fraction
        of a pixel.

        Composites with ``min`` — glyph coverage darkens the page and never
        brightens it — so overlapping marks and adjacent glyphs combine the way
        ink does rather than the later one erasing the earlier.
        """
        baseline_y = top_y + self.ascender
        page_height, page_width = page.shape[:2]

        for glyph in run.glyphs:
            coverage, left, top = self._glyph_bitmap(glyph.gid)
            if not coverage.size:
                continue

            x0 = round(origin_x + glyph.x) + left
            y0 = round(baseline_y - glyph.y) - top
            rows, cols = coverage.shape

            # Clip to the page. A glyph landing off-page is a layout bug, but the
            # renderer must not raise from underneath it - the overflow tests
            # are what catch it.
            src_x0 = max(0, -x0)
            src_y0 = max(0, -y0)
            src_x1 = min(cols, page_width - x0)
            src_y1 = min(rows, page_height - y0)
            if src_x1 <= src_x0 or src_y1 <= src_y0:
                continue

            patch = coverage[src_y0:src_y1, src_x0:src_x1].astype(np.int16)
            target = page[
                y0 + src_y0 : y0 + src_y1,
                x0 + src_x0 : x0 + src_x1,
            ]
            # alpha-blend `fill` over the existing pixels, then keep the darker.
            blended = ((255 - patch) * target.astype(np.int16) + patch * fill) // 255
            np.minimum(target, blended.astype(target.dtype), out=target)


@lru_cache(maxsize=32)
def load_font(path: str, size: int) -> GlyphFont:
    """Build a :class:`GlyphFont`, memoised per ``(path, size)``.

    Font construction parses the whole file twice, once per library. A document
    uses four sizes and the corpus builds 36 documents, so caching turns 144
    parses into 4.
    """
    return GlyphFont(path, size)


def assert_renders_arabic(font: GlyphFont, *, probe: str = ARABIC_PROBE) -> None:
    """Fail loudly when a font cannot render Arabic.

    This is the check whose absence let the corpus ship as tofu. Scheherazade
    New shaped cleanly through `arabic_reshaper` and then rendered as 144
    identical boxes, and nothing between the two noticed.

    No fallback font: substituting another typeface would silently change what
    the benchmark measures.
    """
    if font.has_notdef(probe):
        raise FontCoverageError(
            f"{font.path.name} cannot render Arabic: shaping {probe!r} produced .notdef "
            "glyphs. The font is missing coverage the corpus requires; it is not "
            "substituted, because that would change what the benchmark measures."
        )
