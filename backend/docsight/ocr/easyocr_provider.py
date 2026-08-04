"""EasyOCR provider — the default runtime engine for Arabic and English.

Measured on the development host (docs/environment-report.md):

* Reader construction: **36.3 s** including first-run model download (~100 MB).
  This happens once in :meth:`warmup`, never inside a request.
* Recognition: **~28 s per A4 page at 150 DPI on CPU**. That number is why the
  API is asynchronous (ADR-0004).
* Arabic is returned in **logical order**, so no un-bidi step is needed. This is
  verified by the shared provider contract rather than assumed, because a
  visual-order provider produces valid-looking reversed Arabic that nothing
  downstream can detect (ADR-0006).

EasyOCR 1.7.2 was published 2024-09-24 and declares an unpinned ``torch``
dependency. It runs correctly against torch 2.13 but is effectively
unmaintained, which is precisely why it sits behind the provider interface: the
risk is contained to this one file.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from docsight.logging import get_logger
from docsight.ocr.base import OcrError
from docsight.pages import PageImage
from docsight.schemas.geometry import BoundingBox
from docsight.schemas.ocr import OcrPage, OcrToken
from docsight.text import detect_script, normalize_text

if TYPE_CHECKING:
    import easyocr

logger = get_logger(__name__)

# EasyOCR's Arabic model bundles Latin characters, so ['ar', 'en'] is a valid
# combination. Not every pair is - the engine rejects incompatible scripts.
_MIN_CONFIDENCE = 0.0


def resolve_device(requested: str) -> tuple[str, bool]:
    """Resolve the effective device.

    Returns ``(device_name, use_gpu)``. ``"auto"`` prefers CUDA and falls back to
    CPU cleanly when it is unavailable, so the same configuration works on a
    laptop with a GPU and in a CPU-only CI container.
    """
    if requested == "cpu":
        return "cpu", False

    try:
        import torch
    except ImportError as exc:  # pragma: no cover - torch is an optional extra
        if requested == "cuda":
            raise OcrError("easyocr", "CUDA requested but torch is not installed") from exc
        return "cpu", False

    available = bool(torch.cuda.is_available())
    if requested == "cuda":
        if not available:
            raise OcrError("easyocr", "CUDA requested but torch.cuda.is_available() is False")
        return "cuda", True
    return ("cuda", True) if available else ("cpu", False)


class EasyOcrProvider:
    """Arabic + English OCR via EasyOCR."""

    name = "easyocr"

    def __init__(
        self,
        *,
        languages: list[str] | None = None,
        device: str = "auto",
        model_dir: Path | None = None,
    ) -> None:
        self.languages = list(languages or ["ar", "en"])
        self.requested_device = device
        self.model_dir = model_dir
        self._reader: easyocr.Reader | None = None
        self._device = "cpu"

    @property
    def device(self) -> str:
        return self._device

    def warmup(self) -> None:
        """Construct the reader, downloading models on first use.

        Idempotent. Must be called at process start: paying 36 s of model
        construction inside a request would exceed any sane timeout.
        """
        if self._reader is not None:
            return

        try:
            import easyocr
        except ImportError as exc:
            raise OcrError(
                self.name,
                "easyocr is not installed. Install the OCR extra: `uv sync --extra ocr`",
            ) from exc

        self._device, use_gpu = resolve_device(self.requested_device)
        started = time.perf_counter()

        kwargs: dict[str, Any] = {"gpu": use_gpu, "verbose": False}
        if self.model_dir is not None:
            self.model_dir.mkdir(parents=True, exist_ok=True)
            kwargs["model_storage_directory"] = str(self.model_dir)

        try:
            self._reader = easyocr.Reader(self.languages, **kwargs)
        except Exception as exc:
            raise OcrError(
                self.name,
                f"failed to construct reader for languages {self.languages}: {exc}",
            ) from exc

        logger.info(
            "ocr_warmup_complete",
            provider=self.name,
            device=self._device,
            languages=self.languages,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )

    def read_page(self, page: PageImage) -> OcrPage:
        if self._reader is None:
            self.warmup()
        if self._reader is None:  # pragma: no cover - warmup raises on failure
            raise OcrError(self.name, "reader unavailable after warmup")

        import numpy as np

        array = np.array(page.image.convert("RGB"))
        started = time.perf_counter()
        try:
            detections = self._reader.readtext(array, detail=1)
        except Exception as exc:
            raise OcrError(
                self.name, f"recognition failed on page {page.page_number}: {exc}"
            ) from exc

        tokens = [
            token
            for detection in detections
            if (token := self._to_token(detection, page)) is not None
        ]

        logger.info(
            "ocr_page_complete",
            provider=self.name,
            device=self._device,
            page_number=page.page_number,
            detections=len(tokens),
            duration_ms=int((time.perf_counter() - started) * 1000),
        )

        return OcrPage(
            page_number=page.page_number,
            width=page.width,
            height=page.height,
            tokens=tokens,
            provider=self.name,
            rotation_applied=page.rotation_applied,
        )

    def _to_token(self, detection: Any, page: PageImage) -> OcrToken | None:
        """Convert one EasyOCR detection into a token.

        EasyOCR is untyped and yields ``(polygon, text, confidence)`` where the
        polygon is four corner points — possibly rotated, and occasionally a
        pixel or two outside the image, which ``from_polygon`` clamps. Values are
        coerced to concrete types immediately so nothing untyped escapes this
        adapter.
        """
        try:
            polygon, raw_text, raw_confidence = detection
        except (TypeError, ValueError) as exc:
            raise OcrError(self.name, f"unexpected detection shape: {detection!r}") from exc

        text: str = str(raw_text).strip()
        confidence: float = float(raw_confidence)
        if not text or confidence < _MIN_CONFIDENCE:
            return None

        points: list[tuple[float, float]] = [
            (float(point[0]), float(point[1])) for point in polygon
        ]
        try:
            bbox = BoundingBox.from_polygon(points, page.width, page.height)
        except ValueError:
            # A degenerate polygon (zero width or height after clamping) carries
            # no usable evidence; dropping it is better than raising, since one
            # bad detection should not fail a whole page.
            return None

        return OcrToken(
            text=text,
            normalized_text=normalize_text(text),
            confidence=max(0.0, min(1.0, confidence)),
            bbox=bbox,
            page_number=page.page_number,
            script=detect_script(text),
        )
