"""Tests for Arabic shaping and word-level layout.

This is the most error-prone part of the generator: if word boxes are wrong,
every downstream ground truth is wrong and the evaluation harness silently
measures nonsense. The pixel assertions here are the guard.
"""

from __future__ import annotations

import itertools

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from docsight.schemas.enums import TextDirection
from docsight.text import fold_presentation_forms, normalize_text
from synthetic.fonts import DEV_FONTS, FontsMissingError, fonts_dir, require_fonts
from synthetic.shaping import (
    PlacedWord,
    draw_words,
    layout_words,
    line_extent,
    shape_text,
    shape_word,
    text_width,
)

pytestmark = pytest.mark.usefixtures("_require_fonts")

ARABIC_LINE = "فاتورة ضريبية رقم"
LATIN_LINE = "TAX INVOICE No"


@pytest.fixture(scope="session")
def _require_fonts() -> None:
    try:
        require_fonts(DEV_FONTS)
    except FontsMissingError as exc:
        pytest.skip(str(exc))


@pytest.fixture
def font() -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(fonts_dir() / "NotoNaskhArabic-Regular.ttf"), 34)


class TestShaping:
    def test_arabic_is_shaped_to_presentation_forms(self) -> None:
        shaped = shape_word("فاتورة")
        assert shaped != "فاتورة"
        # Every shaped glyph lives in a Presentation Forms block.
        assert all(0xFB50 <= ord(char) <= 0xFEFF for char in shaped)

    def test_latin_passes_through_unchanged(self) -> None:
        assert shape_word("INVOICE") == "INVOICE"
        assert shape_word("12,450.00") == "12,450.00"

    def test_shaping_is_contextual(self) -> None:
        """The same letter takes a different form by position.

        'ف' standing alone is the isolated form; the same letter opening
        'فاتورة' is the initial form. This is what makes naive
        character-by-character comparison against a shaped string meaningless.
        """
        isolated = shape_word("ف")
        initial = shape_word("فاتورة")[-1]  # last visually == first logically
        assert isolated != initial

    def test_lam_alef_collapses_two_codepoints_into_one(self) -> None:
        """The reason ground truth is never derived from a shaped string."""
        assert len("لا") == 2
        assert len(shape_word("لا")) == 1

    def test_folding_presentation_forms_does_not_restore_logical_order(self) -> None:
        """NFKC undoes the glyph forms but NOT the bidi reordering.

        Verified: fold(shape(s)) == s[::-1] for a pure-Arabic word. The result
        is valid Arabic codepoints in reversed order, which looks plausible and
        is completely wrong.

        Consequence: normalization cannot rescue an OCR provider that returns
        visual order. Providers must return logical order in their own adapter -
        it is a contract, not something the pipeline can repair downstream.
        """
        logical = "فاتورة"
        folded = fold_presentation_forms(shape_word(logical))
        assert folded == logical[::-1]
        assert folded != logical

    def test_normalize_does_not_repair_visual_order_either(self) -> None:
        """The same warning, through the full conservative normalizer."""
        assert normalize_text(shape_text(ARABIC_LINE)) != ARABIC_LINE


class TestLayoutOrdering:
    def test_ltr_words_run_left_to_right(self, font: ImageFont.FreeTypeFont) -> None:
        placed = layout_words(
            LATIN_LINE.split(),
            font,
            anchor_x=50,
            top_y=40,
            direction=TextDirection.LTR,
        )
        assert [w.text for w in placed] == ["TAX", "INVOICE", "No"]
        assert placed[0].x0 < placed[1].x0 < placed[2].x0
        assert placed[0].x0 >= 50

    def test_rtl_first_logical_word_is_rightmost(self, font: ImageFont.FreeTypeFont) -> None:
        """The defining property of RTL layout."""
        placed = layout_words(
            ARABIC_LINE.split(),
            font,
            anchor_x=900,
            top_y=40,
            direction=TextDirection.RTL,
        )
        assert [w.text for w in placed] == ["فاتورة", "ضريبية", "رقم"]
        assert placed[0].x0 > placed[1].x0 > placed[2].x0
        assert placed[0].x1 <= 900

    def test_logical_text_is_preserved_not_the_shaped_form(
        self, font: ImageFont.FreeTypeFont
    ) -> None:
        placed = layout_words(["فاتورة"], font, anchor_x=900, top_y=40, direction=TextDirection.RTL)
        assert placed[0].text == "فاتورة"
        assert placed[0].shaped != "فاتورة"

    def test_whitespace_words_produce_no_box(self, font: ImageFont.FreeTypeFont) -> None:
        placed = layout_words(
            ["A", "   ", "B"], font, anchor_x=50, top_y=40, direction=TextDirection.LTR
        )
        assert [w.text for w in placed] == ["A", "B"]

    def test_empty_input(self, font: ImageFont.FreeTypeFont) -> None:
        assert layout_words([], font, anchor_x=0, top_y=0, direction=TextDirection.LTR) == []

    def test_line_extent_of_empty_raises(self) -> None:
        with pytest.raises(ValueError, match="empty line"):
            line_extent([])


class TestBoxesContainInk:
    """The load-bearing assertions: every recorded box must actually contain the
    pixels of its word, and boxes must not run into each other."""

    @staticmethod
    def _render(
        line: str, direction: TextDirection, font: ImageFont.FreeTypeFont
    ) -> tuple[np.ndarray, list[PlacedWord]]:
        width, height, top_y = 1000, 120, 30
        image = Image.new("L", (width, height), 255)
        draw = ImageDraw.Draw(image)
        anchor_x = width - 40 if direction == TextDirection.RTL else 40
        placed = layout_words(
            line.split(), font, anchor_x=anchor_x, top_y=top_y, direction=direction
        )
        draw_words(draw, placed, font, top_y=top_y)
        return np.array(image), placed

    @pytest.mark.parametrize(
        ("line", "direction"),
        [
            (ARABIC_LINE, TextDirection.RTL),
            (LATIN_LINE, TextDirection.LTR),
            ("المجموع 12,450.00 درهم", TextDirection.RTL),
            ("Total AED 12,450.00", TextDirection.LTR),
        ],
    )
    def test_every_word_box_contains_dark_pixels(
        self, line: str, direction: TextDirection, font: ImageFont.FreeTypeFont
    ) -> None:
        pixels, placed = self._render(line, direction, font)
        for word in placed:
            crop = pixels[int(word.y0) : int(word.y1) + 1, int(word.x0) : int(word.x1) + 1]
            assert crop.size > 0, f"empty crop for {word.text!r}"
            ink_ratio = float((crop < 128).mean())
            assert ink_ratio > 0.01, f"no ink inside box for {word.text!r} (got {ink_ratio:.4f})"

    @pytest.mark.parametrize(
        ("line", "direction"),
        [(ARABIC_LINE, TextDirection.RTL), (LATIN_LINE, TextDirection.LTR)],
    )
    def test_word_boxes_do_not_overlap(
        self, line: str, direction: TextDirection, font: ImageFont.FreeTypeFont
    ) -> None:
        _, placed = self._render(line, direction, font)
        ordered = sorted(placed, key=lambda w: w.x0)
        for left, right in itertools.pairwise(ordered):
            assert left.x1 <= right.x0 + 1.0, f"{left.text!r} and {right.text!r} overlap"

    def test_all_ink_falls_inside_the_union_of_boxes(self, font: ImageFont.FreeTypeFont) -> None:
        """No glyph may render outside the recorded ground truth.

        Catches the failure where shaping widens a word beyond its measured
        advance and ink spills into a region no box claims.
        """
        pixels, placed = self._render(ARABIC_LINE, TextDirection.RTL, font)
        x0, y0, x1, y1 = line_extent(placed)

        mask = np.zeros_like(pixels, dtype=bool)
        mask[int(y0) : int(y1) + 2, int(x0) - 1 : int(x1) + 2] = True
        stray = (pixels < 128) & ~mask
        assert stray.sum() == 0, f"{stray.sum()} ink pixels fell outside the line extent"


class TestMeasurement:
    def test_text_width_is_positive(self, font: ImageFont.FreeTypeFont) -> None:
        assert text_width(ARABIC_LINE, font) > 0
        assert text_width(LATIN_LINE, font) > 0

    def test_longer_text_is_wider(self, font: ImageFont.FreeTypeFont) -> None:
        assert text_width("فاتورة ضريبية", font) > text_width("فاتورة", font)

    def test_layout_is_deterministic(self, font: ImageFont.FreeTypeFont) -> None:
        """Same inputs must give byte-identical geometry across runs."""
        kwargs = {"anchor_x": 900.0, "top_y": 40.0, "direction": TextDirection.RTL}
        first = layout_words(ARABIC_LINE.split(), font, **kwargs)  # type: ignore[arg-type]
        second = layout_words(ARABIC_LINE.split(), font, **kwargs)  # type: ignore[arg-type]
        assert first == second


class TestFontCoverage:
    @pytest.mark.parametrize("spec", DEV_FONTS, ids=lambda s: s.filename)
    def test_dev_fonts_render_both_scripts(self, spec: object) -> None:
        """Every dev font must cover Arabic and Latin.

        The generator mixes both on one page, so a font missing either would
        produce tofu boxes that OCR reads as garbage.
        """
        path = fonts_dir() / spec.filename  # type: ignore[attr-defined]
        font = ImageFont.truetype(str(path), 32)
        assert text_width("TAX INVOICE 12,450.00", font) > 0
        assert text_width("فاتورة ضريبية", font) > 0
