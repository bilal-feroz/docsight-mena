"""OCR output models.

The critical invariant: ``text`` is always in **logical order** and standard
Unicode. Never visual order, never Arabic Presentation Forms.

EasyOCR was verified during probing to return Arabic in logical order already
(docs/environment-report.md C3). A provider that does not must convert inside
its own adapter, so nothing downstream has to ask which order it is looking at.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, computed_field

from docsight.schemas.enums import Script, TextDirection
from docsight.schemas.geometry import BoundingBox


class OcrToken(BaseModel):
    """A single recognised text unit with its position and confidence."""

    model_config = ConfigDict(frozen=True)

    text: str = Field(min_length=1)
    normalized_text: str = ""
    confidence: float = Field(ge=0.0, le=1.0)
    bbox: BoundingBox
    page_number: int = Field(ge=1)
    script: Script = Script.OTHER

    @computed_field  # type: ignore[prop-decorator]
    @property
    def direction(self) -> TextDirection:
        """Reading direction implied by this token's script."""
        return TextDirection.RTL if self.script == Script.ARAB else TextDirection.LTR


class OcrLine(BaseModel):
    """Tokens grouped into one visual line, ordered logically.

    ``tokens`` are stored in **reading order** for the line's direction: for an
    RTL line the first token is the rightmost on the page. This is why ``text``
    is joined blindly — the ordering decision was made once, during line
    assembly, rather than repeated at every consumer.
    """

    tokens: list[OcrToken] = Field(min_length=1)
    direction: TextDirection = TextDirection.LTR
    page_number: int = Field(ge=1)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def text(self) -> str:
        return " ".join(token.text for token in self.tokens)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def normalized_text(self) -> str:
        return " ".join(token.normalized_text or token.text for token in self.tokens)

    @property
    def bbox(self) -> BoundingBox:
        return BoundingBox.merge([token.bbox for token in self.tokens])

    @property
    def confidence(self) -> float:
        """Minimum token confidence.

        Minimum, not mean: a line is only as trustworthy as its worst token, and
        a mean lets one badly-misread number hide behind five clean words.
        """
        return min(token.confidence for token in self.tokens)


class OcrPage(BaseModel):
    """All OCR output for one page."""

    page_number: int = Field(ge=1)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    tokens: list[OcrToken] = Field(default_factory=list)
    lines: list[OcrLine] = Field(default_factory=list)
    provider: str = ""
    rotation_applied: int = 0
    """Degrees of correction applied before OCR. All boxes are in the corrected
    frame, so this is informational for the UI rather than a transform to undo."""

    @property
    def is_empty(self) -> bool:
        return not self.tokens

    @property
    def mean_confidence(self) -> float:
        if not self.tokens:
            return 0.0
        return sum(t.confidence for t in self.tokens) / len(self.tokens)

    def tokens_in(self, region: BoundingBox) -> list[OcrToken]:
        """Tokens whose box overlaps ``region``, in document order."""
        return [t for t in self.tokens if t.bbox.overlaps(region)]


class OcrResult(BaseModel):
    """OCR output for a whole document."""

    pages: list[OcrPage] = Field(default_factory=list)
    provider: str = ""
    duration_ms: int = 0

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def all_tokens(self) -> list[OcrToken]:
        return [token for page in self.pages for token in page.tokens]
