"""The page image passed between pipeline stages.

A plain dataclass rather than a Pydantic model because it wraps a PIL image,
which has no meaningful serialised form and must never cross the API boundary.

**Coordinate invariant:** orientation correction runs *before* OCR, so every
bounding box produced downstream is expressed in this page's own frame.
``rotation_applied`` records what was done so the UI can show the same corrected
image the boxes belong to; it is never a transform to undo later.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from PIL import Image


@dataclass(frozen=True)
class PageImage:
    """One rendered, orientation-corrected page."""

    image: Image.Image
    page_number: int
    rotation_applied: int = 0
    source_id: str | None = None
    """Identifier of the originating document.

    Used by the ``oracle`` OCR provider to locate the matching ground truth.
    Real providers ignore it.
    """

    def __post_init__(self) -> None:
        if self.page_number < 1:
            raise ValueError(f"page_number is 1-based, got {self.page_number}")

    @property
    def width(self) -> int:
        return self.image.width

    @property
    def height(self) -> int:
        return self.image.height

    @property
    def size(self) -> tuple[int, int]:
        return self.image.size

    def to_grayscale(self) -> PageImage:
        if self.image.mode == "L":
            return self
        return replace(self, image=self.image.convert("L"))

    def with_image(self, image: Image.Image, *, rotation_applied: int | None = None) -> PageImage:
        """Return a copy carrying a new image, preserving provenance."""
        return replace(
            self,
            image=image,
            rotation_applied=(
                self.rotation_applied if rotation_applied is None else rotation_applied
            ),
        )
