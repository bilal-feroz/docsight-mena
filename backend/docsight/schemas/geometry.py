"""Spatial primitives.

Every box carries the dimensions of the frame it belongs to. This is the single
most important invariant in the system: a bounding box without its frame is
meaningless, and mixing frames is the classic cause of overlay misalignment.

Orientation correction happens *before* OCR, so all boxes are expressed in
corrected-page coordinates, with the origin at the top-left.
"""

from __future__ import annotations

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class BoundingBox(BaseModel):
    """An axis-aligned rectangle in page-pixel coordinates.

    Coordinates are pixels with a top-left origin, matching both Pillow and the
    browser. ``page_width``/``page_height`` describe the frame, letting the
    frontend scale by ``rendered_width / page_width`` without the backend
    knowing the display size.

    Normalised 0-1 coordinates were rejected: they make "is this box inside the
    page?" untestable, and that assertion has caught real coordinate bugs.
    """

    model_config = ConfigDict(frozen=True)

    x0: float = Field(ge=0)
    y0: float = Field(ge=0)
    x1: float = Field(ge=0)
    y1: float = Field(ge=0)
    page_width: int = Field(gt=0)
    page_height: int = Field(gt=0)

    @model_validator(mode="after")
    def _check_geometry(self) -> Self:
        if self.x1 <= self.x0:
            raise ValueError(f"x1 ({self.x1}) must be greater than x0 ({self.x0})")
        if self.y1 <= self.y0:
            raise ValueError(f"y1 ({self.y1}) must be greater than y0 ({self.y0})")
        if self.x1 > self.page_width:
            raise ValueError(f"x1 ({self.x1}) exceeds page width ({self.page_width})")
        if self.y1 > self.page_height:
            raise ValueError(f"y1 ({self.y1}) exceeds page height ({self.page_height})")
        return self

    # --- geometry ---

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def area(self) -> float:
        return self.width * self.height

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)

    @property
    def center_x(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def center_y(self) -> float:
        return (self.y0 + self.y1) / 2

    def _require_same_frame(self, other: BoundingBox) -> None:
        if (self.page_width, self.page_height) != (other.page_width, other.page_height):
            raise ValueError(
                "cannot compare boxes from different frames: "
                f"{self.page_width}x{self.page_height} vs "
                f"{other.page_width}x{other.page_height}"
            )

    def intersection_area(self, other: BoundingBox) -> float:
        """Area of overlap. Zero when the boxes do not overlap."""
        self._require_same_frame(other)
        dx = min(self.x1, other.x1) - max(self.x0, other.x0)
        dy = min(self.y1, other.y1) - max(self.y0, other.y0)
        if dx <= 0 or dy <= 0:
            return 0.0
        return dx * dy

    def iou(self, other: BoundingBox) -> float:
        """Intersection over union, in ``[0, 1]``.

        The evidence-quality metric in the evaluation harness is built on this.
        """
        self._require_same_frame(other)
        intersection = self.intersection_area(other)
        if intersection == 0.0:
            return 0.0
        union = self.area + other.area - intersection
        return intersection / union if union > 0 else 0.0

    def contains(self, other: BoundingBox) -> bool:
        """True when ``other`` lies entirely within this box."""
        self._require_same_frame(other)
        return (
            self.x0 <= other.x0
            and self.y0 <= other.y0
            and self.x1 >= other.x1
            and self.y1 >= other.y1
        )

    def overlaps(self, other: BoundingBox) -> bool:
        return self.intersection_area(other) > 0

    def horizontal_overlap_ratio(self, other: BoundingBox) -> float:
        """Fraction of the narrower box's width that overlaps horizontally.

        Used by table reconstruction to decide whether two tokens belong to the
        same column, independent of their vertical distance.
        """
        self._require_same_frame(other)
        overlap = min(self.x1, other.x1) - max(self.x0, other.x0)
        if overlap <= 0:
            return 0.0
        return overlap / min(self.width, other.width)

    def vertical_overlap_ratio(self, other: BoundingBox) -> float:
        """Fraction of the shorter box's height that overlaps vertically.

        Used by line assembly to group tokens into the same text line. This is
        script-agnostic, which is what makes it work for both RTL and LTR.
        """
        self._require_same_frame(other)
        overlap = min(self.y1, other.y1) - max(self.y0, other.y0)
        if overlap <= 0:
            return 0.0
        return overlap / min(self.height, other.height)

    def union(self, other: BoundingBox) -> BoundingBox:
        """Smallest box containing both. Used when merging tokens into a line."""
        self._require_same_frame(other)
        return BoundingBox(
            x0=min(self.x0, other.x0),
            y0=min(self.y0, other.y0),
            x1=max(self.x1, other.x1),
            y1=max(self.y1, other.y1),
            page_width=self.page_width,
            page_height=self.page_height,
        )

    @classmethod
    def merge(cls, boxes: list[BoundingBox]) -> BoundingBox:
        """Union of several boxes. Raises on an empty list."""
        if not boxes:
            raise ValueError("cannot merge an empty list of boxes")
        result = boxes[0]
        for box in boxes[1:]:
            result = result.union(box)
        return result

    @classmethod
    def from_polygon(
        cls, points: list[tuple[float, float]], page_width: int, page_height: int
    ) -> BoundingBox:
        """Axis-aligned box enclosing a polygon.

        OCR detectors return quadrilaterals (EasyOCR returns four corner points).
        Coordinates are clamped into the page: detectors routinely return points
        a pixel or two outside the image, and rejecting those would discard
        otherwise-valid detections.
        """
        if not points:
            raise ValueError("cannot build a box from an empty polygon")
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        return cls(
            x0=max(0.0, min(xs)),
            y0=max(0.0, min(ys)),
            x1=min(float(page_width), max(xs)),
            y1=min(float(page_height), max(ys)),
            page_width=page_width,
            page_height=page_height,
        )
