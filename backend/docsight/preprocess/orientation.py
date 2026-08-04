"""Page orientation detection and correction.

Runs **before** OCR, so every bounding box downstream is expressed in the
corrected frame. ``PageImage.rotation_applied`` records what was done so the UI
can serve the same corrected image the boxes belong to; it is never a transform
for a consumer to undo.

Method: horizontal text produces widely-varying row ink-sums — dense across a
line, near-zero in the gap between lines — while column sums stay comparatively
flat. Rotating the page swaps which projection carries that structure. The
signal is script-agnostic, which is why it works unchanged for Arabic and
English.

**Documented limitation:** this distinguishes portrait text from landscape text.
It does *not* detect a 180° flip, because an upside-down page has an identical
projection profile. Resolving that needs content-aware scoring — running OCR at
several orientations and comparing confidence — which costs a full OCR pass per
candidate and is deferred. Pages are therefore assumed to be upright or rotated
a quarter turn, and the assumption is reported in the result rather than hidden.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image

from docsight.pages import PageImage

# Analysis is done on a downscaled copy: orientation is a coarse property and
# full resolution costs time without changing the answer.
_ANALYSIS_WIDTH = 800

# Ink threshold on an 8-bit grayscale page. Documents are dark-on-light.
_INK_THRESHOLD = 160

# How much more structured one projection must be before a page is called
# rotated. A near-tie means no confident signal, and leaving the page alone is
# the safer failure: rotating a correct page is worse than not rotating a
# rotated one, because it breaks a document that would otherwise have worked.
_DECISION_MARGIN = 1.25


@dataclass(frozen=True)
class OrientationResult:
    """What orientation analysis concluded."""

    rotation: int
    """Degrees the page must be rotated counter-clockwise to become upright."""
    confidence: float
    """Ratio between the two projection variances, normalised to 0-1."""
    notes: list[str]


def _ink_profiles(image: Image.Image) -> tuple[np.ndarray, np.ndarray]:
    """Row and column ink counts for a downscaled grayscale copy."""
    scale = min(1.0, _ANALYSIS_WIDTH / max(image.width, 1))
    if scale < 1.0:
        size = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
        working = image.convert("L").resize(size, Image.Resampling.BILINEAR)
    else:
        working = image.convert("L")

    ink = np.asarray(working) < _INK_THRESHOLD
    return ink.sum(axis=1).astype(np.float64), ink.sum(axis=0).astype(np.float64)


def _structure(profile: np.ndarray) -> float:
    """How strongly a projection alternates between text and whitespace.

    Uses the coefficient of variation rather than raw variance so the score does
    not simply track how much ink is on the page — otherwise a dense page would
    always outscore a sparse one regardless of orientation.
    """
    mean = float(profile.mean())
    if mean <= 0:
        return 0.0
    return float(profile.std() / mean)


def detect_orientation(image: Image.Image) -> OrientationResult:
    """Detect whether a page needs a quarter-turn to become upright."""
    rows, columns = _ink_profiles(image)
    if rows.size == 0 or columns.size == 0:
        return OrientationResult(0, 0.0, ["page has no analysable pixels"])

    horizontal_text = _structure(rows)
    vertical_text = _structure(columns)

    if horizontal_text <= 0 and vertical_text <= 0:
        return OrientationResult(0, 0.0, ["page appears blank"])

    if vertical_text > horizontal_text * _DECISION_MARGIN:
        ratio = vertical_text / max(horizontal_text, 1e-6)
        return OrientationResult(
            rotation=90,
            confidence=min(1.0, ratio / (ratio + 1)),
            notes=[
                "text lines run vertically; rotated a quarter turn. "
                "A 180-degree flip cannot be detected by projection profile."
            ],
        )

    ratio = horizontal_text / max(vertical_text, 1e-6)
    return OrientationResult(
        rotation=0,
        confidence=min(1.0, ratio / (ratio + 1)),
        notes=[],
    )


def correct_orientation(page: PageImage) -> tuple[PageImage, OrientationResult]:
    """Rotate a page upright, returning the new page and what was decided."""
    result = detect_orientation(page.image)
    if result.rotation == 0:
        return page, result

    rotated = page.image.rotate(result.rotation, expand=True, fillcolor=(255, 255, 255))
    return page.with_image(rotated, rotation_applied=result.rotation), result
