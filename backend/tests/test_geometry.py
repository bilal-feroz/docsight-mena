"""Tests for bounding-box geometry.

These assertions are load-bearing: box validity is how the evaluation harness
detects coordinate-frame bugs, which are the most common and most invisible
defect in a document-AI pipeline.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from docsight.schemas.geometry import BoundingBox

PAGE = {"page_width": 1000, "page_height": 2000}


def box(x0: float, y0: float, x1: float, y1: float, **kw: int) -> BoundingBox:
    return BoundingBox(x0=x0, y0=y0, x1=x1, y1=y1, **{**PAGE, **kw})


class TestValidation:
    def test_valid_box(self) -> None:
        b = box(10, 20, 110, 70)
        assert (b.width, b.height, b.area) == (100.0, 50.0, 5000.0)
        assert b.center == (60.0, 45.0)

    @pytest.mark.parametrize(
        ("x0", "y0", "x1", "y1", "reason"),
        [
            (100, 10, 100, 50, "zero width"),
            (100, 10, 50, 50, "inverted x"),
            (10, 100, 50, 100, "zero height"),
            (10, 100, 50, 50, "inverted y"),
        ],
    )
    def test_degenerate_boxes_rejected(
        self, x0: float, y0: float, x1: float, y1: float, reason: str
    ) -> None:
        with pytest.raises(ValidationError):
            box(x0, y0, x1, y1)

    def test_box_outside_page_rejected(self) -> None:
        """A box must lie inside its own frame.

        The evaluation harness reports box validity as a metric; anything less
        than 1.0 means a transform was applied in the wrong frame.
        """
        with pytest.raises(ValidationError):
            box(10, 10, 1001, 50)
        with pytest.raises(ValidationError):
            box(10, 10, 50, 2001)

    def test_negative_coordinates_rejected(self) -> None:
        with pytest.raises(ValidationError):
            box(-1, 10, 50, 50)

    def test_box_is_frozen(self) -> None:
        b = box(10, 10, 50, 50)
        with pytest.raises(ValidationError):
            b.x0 = 5


class TestFrameSafety:
    """Comparing boxes across frames is always a bug; it must raise, not silently
    return a plausible-looking number."""

    def test_iou_across_frames_raises(self) -> None:
        a = box(10, 10, 50, 50)
        b = box(10, 10, 50, 50, page_width=500, page_height=1000)
        with pytest.raises(ValueError, match="different frames"):
            a.iou(b)

    def test_union_across_frames_raises(self) -> None:
        a = box(10, 10, 50, 50)
        b = box(10, 10, 50, 50, page_width=500, page_height=1000)
        with pytest.raises(ValueError, match="different frames"):
            a.union(b)


class TestIou:
    def test_identical_boxes(self) -> None:
        b = box(10, 10, 110, 110)
        assert b.iou(b) == pytest.approx(1.0)

    def test_disjoint_boxes(self) -> None:
        assert box(0, 0, 10, 10).iou(box(100, 100, 110, 110)) == 0.0

    def test_touching_edges_do_not_overlap(self) -> None:
        assert box(0, 0, 10, 10).iou(box(10, 0, 20, 10)) == 0.0

    def test_half_overlap(self) -> None:
        # 100x100 boxes offset by 50 in x -> intersection 50*100=5000,
        # union 10000+10000-5000=15000 -> 1/3
        a, b = box(0, 0, 100, 100), box(50, 0, 150, 100)
        assert a.iou(b) == pytest.approx(1 / 3)

    def test_contained_box(self) -> None:
        # inner 50x50=2500 inside outer 100x100=10000 -> 2500/10000
        outer, inner = box(0, 0, 100, 100), box(25, 25, 75, 75)
        assert outer.iou(inner) == pytest.approx(0.25)

    def test_iou_is_symmetric(self) -> None:
        a, b = box(0, 0, 100, 100), box(40, 40, 160, 160)
        assert a.iou(b) == pytest.approx(b.iou(a))


class TestContainment:
    def test_contains(self) -> None:
        assert box(0, 0, 100, 100).contains(box(10, 10, 90, 90))

    def test_does_not_contain_partial_overlap(self) -> None:
        assert not box(0, 0, 100, 100).contains(box(50, 50, 150, 150))

    def test_contains_itself(self) -> None:
        b = box(10, 10, 90, 90)
        assert b.contains(b)


class TestOverlapRatios:
    def test_vertical_overlap_groups_same_line(self) -> None:
        """Two tokens on the same text line overlap vertically almost entirely.

        This is the script-agnostic signal line assembly uses, which is why it
        works unchanged for RTL and LTR.
        """
        left = box(10, 100, 100, 130)
        right = box(200, 102, 300, 132)
        assert left.vertical_overlap_ratio(right) > 0.9

    def test_vertical_overlap_separates_different_lines(self) -> None:
        assert box(10, 100, 100, 130).vertical_overlap_ratio(box(10, 200, 100, 230)) == 0.0

    def test_horizontal_overlap_groups_same_column(self) -> None:
        top = box(400, 100, 500, 130)
        bottom = box(402, 200, 498, 230)
        assert top.horizontal_overlap_ratio(bottom) > 0.9

    def test_ratio_uses_smaller_box_as_denominator(self) -> None:
        """A short token fully inside a tall one is fully overlapped."""
        tall, short = box(10, 0, 100, 200), box(10, 50, 100, 100)
        assert tall.vertical_overlap_ratio(short) == pytest.approx(1.0)


class TestMerge:
    def test_union_of_two(self) -> None:
        merged = box(10, 20, 50, 60).union(box(100, 5, 200, 40))
        assert (merged.x0, merged.y0, merged.x1, merged.y1) == (10, 5, 200, 60)

    def test_merge_many(self) -> None:
        merged = BoundingBox.merge([box(10, 10, 20, 20), box(50, 5, 60, 15), box(30, 40, 40, 50)])
        assert (merged.x0, merged.y0, merged.x1, merged.y1) == (10, 5, 60, 50)

    def test_merge_single(self) -> None:
        b = box(10, 10, 20, 20)
        assert BoundingBox.merge([b]) == b

    def test_merge_empty_raises(self) -> None:
        with pytest.raises(ValueError, match="empty list"):
            BoundingBox.merge([])


class TestFromPolygon:
    def test_axis_aligned_quad(self) -> None:
        """EasyOCR returns four corner points; we need the enclosing box."""
        b = BoundingBox.from_polygon([(10, 20), (110, 20), (110, 70), (10, 70)], 1000, 2000)
        assert (b.x0, b.y0, b.x1, b.y1) == (10, 20, 110, 70)

    def test_rotated_quad_encloses_all_points(self) -> None:
        b = BoundingBox.from_polygon([(50, 10), (110, 30), (100, 70), (40, 50)], 1000, 2000)
        assert (b.x0, b.y0, b.x1, b.y1) == (40, 10, 110, 70)

    def test_out_of_bounds_points_are_clamped(self) -> None:
        """Detectors routinely return points a pixel or two off the image.

        Clamping keeps an otherwise-valid detection; rejecting would discard it.
        """
        b = BoundingBox.from_polygon([(-5, -3), (1010, -3), (1010, 60), (-5, 60)], 1000, 2000)
        assert (b.x0, b.y0, b.x1, b.y1) == (0, 0, 1000, 60)

    def test_empty_polygon_raises(self) -> None:
        with pytest.raises(ValueError, match="empty polygon"):
            BoundingBox.from_polygon([], 1000, 2000)


class TestSerialization:
    def test_round_trip(self) -> None:
        original = box(10.5, 20.25, 110.75, 70.5)
        assert BoundingBox.model_validate_json(original.model_dump_json()) == original

    def test_frame_survives_round_trip(self) -> None:
        """Losing the frame on the wire would break every overlay downstream."""
        payload = box(10, 20, 110, 70).model_dump()
        assert payload["page_width"] == 1000
        assert payload["page_height"] == 2000
