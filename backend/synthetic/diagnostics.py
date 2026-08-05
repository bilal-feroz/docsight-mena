"""Render side-by-side proof that the Arabic rendering fix works.

    python -m synthetic.diagnostics

Writes a compact strip to ``reports/rendering-diagnostics/`` comparing the old
Presentation Forms pipeline against the corrected HarfBuzz one, on the font that
was broken.

This exists because the defect it documents was invisible to every string-level
assertion in the repository. The evidence has to be pixels, and pixels have to
be looked at.

The "before" column reproduces the old pipeline exactly — ``arabic_reshaper``
plus ``python-bidi`` into Presentation Forms, drawn with Pillow. Those two
libraries are still installed for OCR-output normalization, so this is the real
former behaviour rather than a mock of it.
"""

from __future__ import annotations

from pathlib import Path

import arabic_reshaper
import numpy as np
from bidi.algorithm import get_display
from PIL import Image, ImageDraw, ImageFont

from docsight.config import REPO_ROOT, ensure_utf8_stdio
from docsight.schemas.enums import TextDirection
from synthetic.fonts import ALL_FONTS, fonts_dir, require_fonts
from synthetic.glyphs import load_font
from synthetic.shaping import draw_words, layout_words

OUT_DIR = REPO_ROOT / "reports" / "rendering-diagnostics"

_SAMPLE_SIZE = 34
_ROW_HEIGHT = 74
_LABEL_WIDTH = 300
_SAMPLE_WIDTH = 560

SAMPLES: tuple[tuple[str, str, TextDirection], ...] = (
    ("Arabic — title", "فاتورة ضريبية", TextDirection.RTL),
    ("Arabic — vendor", "خط الأرز الصناعية", TextDirection.RTL),
    ("Arabic — totals", "ضريبة القيمة المضافة", TextDirection.RTL),
    ("Mixed Arabic-English", "TAX INVOICE / فاتورة ضريبية", TextDirection.RTL),
    ("Mixed — label + value", "TRN / الرقم الضريبي: 336916494971273", TextDirection.RTL),
    ("English control", "TAX INVOICE  AED 12,450.00", TextDirection.LTR),
)


def _old_pipeline_tile(text: str, font_path: Path, *, rtl: bool) -> np.ndarray:
    """Reproduce the Presentation Forms rendering this change replaced.

    Rendered into its own tile so an over-wide sample is clipped to its column
    instead of bleeding across the comparison.
    """
    tile = Image.new("L", (_SAMPLE_WIDTH, _ROW_HEIGHT), 255)
    draw = ImageDraw.Draw(tile)
    font = ImageFont.truetype(str(font_path), _SAMPLE_SIZE)
    shaped = get_display(arabic_reshaper.reshape(text))
    width = font.getlength(shaped)
    x = _SAMPLE_WIDTH - width - 12 if rtl else 12
    draw.text((x, 10), shaped, font=font, fill=0)
    return np.asarray(tile).copy()


def _new_pipeline_tile(text: str, font_path: Path, *, direction: TextDirection) -> np.ndarray:
    tile = np.full((_ROW_HEIGHT, _SAMPLE_WIDTH), 255, dtype=np.uint8)
    font = load_font(str(font_path), _SAMPLE_SIZE)
    anchor = _SAMPLE_WIDTH - 12 if direction == TextDirection.RTL else 12
    placed = layout_words(text.split(), font, anchor_x=anchor, top_y=10, direction=direction)
    draw_words(tile, placed, font, top_y=10)
    return tile


def render_comparison(font_filename: str = "ScheherazadeNew-Regular.ttf") -> Image.Image:
    """One strip: label, old rendering, corrected rendering, per sample."""
    font_path = fonts_dir() / font_filename
    width = _LABEL_WIDTH + 2 * _SAMPLE_WIDTH + 40
    height = _ROW_HEIGHT * (len(SAMPLES) + 1) + 20
    pixels = np.full((height, width), 255, dtype=np.uint8)

    label_font = ImageFont.truetype(str(fonts_dir() / "Amiri-Regular.ttf"), 19)
    before_x = _LABEL_WIDTH
    after_x = _LABEL_WIDTH + _SAMPLE_WIDTH + 20

    for index, (_label, text, direction) in enumerate(SAMPLES):
        top = _ROW_HEIGHT * (index + 1) + 10
        rtl = direction == TextDirection.RTL
        pixels[top : top + _ROW_HEIGHT, before_x : before_x + _SAMPLE_WIDTH] = _old_pipeline_tile(
            text, font_path, rtl=rtl
        )
        pixels[top : top + _ROW_HEIGHT, after_x : after_x + _SAMPLE_WIDTH] = _new_pipeline_tile(
            text, font_path, direction=direction
        )

    # Headers, row labels and rules last, so nothing can be drawn over them.
    canvas = Image.fromarray(pixels, mode="L")
    draw = ImageDraw.Draw(canvas)
    draw.text((14, 24), font_filename.replace(".ttf", ""), font=label_font, fill=90)
    draw.text((before_x + 12, 24), "BEFORE - Presentation Forms", font=label_font, fill=90)
    draw.text((after_x + 12, 24), "AFTER - HarfBuzz glyphs", font=label_font, fill=90)
    draw.line([(0, _ROW_HEIGHT - 6), (width, _ROW_HEIGHT - 6)], fill=180, width=1)
    draw.line([(after_x - 10, 8), (after_x - 10, height - 8)], fill=210, width=1)
    for index, (label, _text, _direction) in enumerate(SAMPLES):
        draw.text((14, _ROW_HEIGHT * (index + 1) + 30), label, font=label_font, fill=60)
    return canvas


def main() -> int:
    ensure_utf8_stdio()
    require_fonts(ALL_FONTS)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    for spec in ALL_FONTS:
        image = render_comparison(spec.filename)
        target = OUT_DIR / f"before-after-{spec.filename.replace('.ttf', '')}.png"
        image.save(target, optimize=True)
        print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
