"""RapidOCR provider — PaddleOCR's models without PaddlePaddle.

ADR-0003 rejected PaddleOCR as the default for two reasons and named RapidOCR
as the credible way to get the models anyway. Both reasons were re-checked here
rather than inherited (docs/ocr-provider-research.md):

* **No second deep-learning framework.** These are the PP-OCR models exported to
  ONNX, so the runtime is ONNX Runtime (~13 MB) rather than ``paddlepaddle``
  alongside torch. The ``rapidocr`` extra is deliberately separate from ``ocr``
  for exactly this reason.
* **Reading order.** PaddleOCR is documented to return Arabic in *visual* order,
  which the provider contract forbids and which normalization cannot repair
  (ADR-0006). Measured on this stack, the ONNX ``arabic_PP-OCRv5_rec_mobile``
  path returns **logical** order with no Presentation Forms — logical similarity
  100 against reversed 67 on a rendered Arabic invoice. Its *word-level* output
  does not, which is why :func:`_iter_detections` exists. Both are decided by
  ``assert_reads_logical_order`` in this provider's test suite rather than
  trusted, because a visual-order provider produces plausible reversed Arabic
  that nothing downstream can detect.

Word-level boxes are requested (``return_word_box=True``) and used wherever they
are safe. EasyOCR returns whole phrases — ``Invoice No.INV-2026-612317`` as one
detection — which fuses a label to its own value and is worse evidence for
label-anchored extraction.

Models are ~20 MB total (7.65 MB for the Arabic recogniser) against EasyOCR's
~100 MB, downloaded on first use and checksummed by the library.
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
    from rapidocr import RapidOCR

logger = get_logger(__name__)

_CUDA_PROVIDER = "CUDAExecutionProvider"


def resolve_device(requested: str) -> str:
    """Resolve the effective ONNX Runtime device.

    ``auto`` prefers CUDA and falls back to CPU cleanly, so one configuration
    works on a laptop with a GPU and in a CPU-only container. ``cuda`` is a
    demand, not a preference: silently running 40x slower on CPU because the
    ``onnxruntime-gpu`` wheel is missing is worse than failing.
    """
    if requested == "cpu":
        return "cpu"

    try:
        import onnxruntime
    except ImportError as exc:  # pragma: no cover - onnxruntime is an extra
        if requested == "cuda":
            raise OcrError("rapidocr", "CUDA requested but onnxruntime is not installed") from exc
        return "cpu"

    available = _CUDA_PROVIDER in onnxruntime.get_available_providers()
    if requested == "cuda" and not available:
        raise OcrError(
            "rapidocr",
            f"CUDA requested but onnxruntime has no {_CUDA_PROVIDER}. "
            "The CPU wheel cannot use a GPU; install onnxruntime-gpu instead.",
        )
    return "cuda" if available else "cpu"


class RapidOcrProvider:
    """Arabic + English OCR via RapidOCR's ONNX PP-OCR models."""

    name = "rapidocr"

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
        self._engine: RapidOCR | None = None
        self._device = "cpu"
        self._version = "unknown"

    @property
    def device(self) -> str:
        return self._device

    @property
    def version(self) -> str:
        return self._version

    def _recognition_language(self) -> str:
        """Pick the recognition model.

        The Arabic model's dictionary includes Latin characters, so it is the
        correct choice for Arabic-only *and* for bilingual pages; the English
        model cannot read Arabic at all. Detection is script-agnostic — it finds
        text regions, not letters — so the same detector serves both.
        """
        return "arabic" if "ar" in self.languages else "en"

    def warmup(self) -> None:
        """Construct the engine, downloading models on first use.

        Idempotent, and called once at worker start rather than per request for
        the same reason as every other provider.
        """
        if self._engine is not None:
            return

        try:
            from rapidocr import EngineType, LangDet, LangRec, ModelType, OCRVersion, RapidOCR
        except ImportError as exc:
            raise OcrError(
                self.name,
                "rapidocr is not installed. Install the extra: `uv sync --extra rapidocr`",
            ) from exc

        self._device = resolve_device(self.requested_device)
        started = time.perf_counter()

        lang_rec = LangRec.ARABIC if self._recognition_language() == "arabic" else LangRec.EN
        params: dict[str, Any] = {
            "Det.engine_type": EngineType.ONNXRUNTIME,
            "Det.lang_type": LangDet.CH,
            "Det.model_type": ModelType.MOBILE,
            "Det.ocr_version": OCRVersion.PPOCRV5,
            "Det.engine_cfg.use_cuda": self._device == "cuda",
            "Rec.engine_type": EngineType.ONNXRUNTIME,
            "Rec.lang_type": lang_rec,
            "Rec.model_type": ModelType.MOBILE,
            "Rec.ocr_version": OCRVersion.PPOCRV5,
            "Rec.engine_cfg.use_cuda": self._device == "cuda",
        }
        if self.model_dir is not None:
            self.model_dir.mkdir(parents=True, exist_ok=True)

        try:
            self._engine = RapidOCR(params=params)
        except Exception as exc:
            raise OcrError(
                self.name, f"failed to construct engine for languages {self.languages}: {exc}"
            ) from exc

        self._version = _installed_version()

        logger.info(
            "ocr_warmup_complete",
            provider=self.name,
            device=self._device,
            version=self._version,
            languages=self.languages,
            duration_ms=int((time.perf_counter() - started) * 1000),
        )

    def read_page(self, page: PageImage) -> OcrPage:
        if self._engine is None:
            self.warmup()
        if self._engine is None:  # pragma: no cover - warmup raises on failure
            raise OcrError(self.name, "engine unavailable after warmup")

        import numpy as np

        array = np.array(page.image.convert("RGB"))
        started = time.perf_counter()
        try:
            result = self._engine(array, return_word_box=True)
        except Exception as exc:
            raise OcrError(
                self.name, f"recognition failed on page {page.page_number}: {exc}"
            ) from exc

        tokens = [
            token
            for detection in _iter_detections(result)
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
        """Convert one word detection into a token.

        RapidOCR is untyped and yields ``(text, score, polygon)`` per word, the
        polygon being four corner points. Values are coerced immediately so
        nothing untyped escapes this adapter.
        """
        try:
            raw_text, raw_confidence, polygon = detection
        except (TypeError, ValueError) as exc:
            raise OcrError(self.name, f"unexpected detection shape: {detection!r}") from exc

        text: str = str(raw_text).strip()
        if not text:
            return None

        points: list[tuple[float, float]] = [
            (float(point[0]), float(point[1])) for point in polygon
        ]
        try:
            bbox = BoundingBox.from_polygon(points, page.width, page.height)
        except ValueError:
            # A degenerate polygon carries no usable evidence. Dropping it beats
            # failing a whole page over one bad detection.
            return None

        return OcrToken(
            text=text,
            normalized_text=normalize_text(text),
            confidence=max(0.0, min(1.0, float(raw_confidence))),
            bbox=bbox,
            page_number=page.page_number,
            script=detect_script(text),
        )


def _has_arabic(text: str) -> bool:
    return any(0x0600 <= ord(char) <= 0x06FF for char in text)


def _line_detections(result: Any) -> list[tuple[Any, Any, Any]]:
    boxes = getattr(result, "boxes", None)
    texts = getattr(result, "txts", None)
    scores = getattr(result, "scores", None)
    if boxes is None or texts is None or scores is None:
        return []
    return [(text, score, box) for text, score, box in zip(texts, scores, boxes, strict=True)]


def _iter_detections(result: Any) -> list[tuple[Any, Any, Any]]:
    """Choose word-level or line-level evidence, per line, by script.

    Word boxes are the better evidence — EasyOCR returns
    ``Invoice No.INV-2026-612317`` as one detection, fusing a label to its own
    value, and word boxes avoid that. But RapidOCR derives them by slicing the
    recognised line left to right, which is *visual* order, and on an RTL line
    that hands back each word's characters reversed. Measured against the shared
    contract assertion: reversed text scored 100 where logical scored 60.

    ADR-0006 is unambiguous that this cannot be repaired downstream — NFKC folds
    Presentation Forms but does not undo bidi, so reversed Arabic normalizes
    into valid Arabic in the wrong order, which looks entirely plausible and is
    silently wrong. So the rule is: **any line containing Arabic is emitted
    whole**, at line level, where recognition returns logical order (verified,
    100 vs 67); everything else is emitted as words.

    This is a deliberate trade, not a workaround: precise evidence on Latin
    lines, correct text everywhere. Line-level Arabic is no worse than EasyOCR,
    which is phrase-level for every script.
    """
    lines = _line_detections(result)
    words = getattr(result, "word_results", None)
    if not words or len(words) != len(lines):
        # No word boxes, or a shape this adapter cannot align with confidence.
        # Coarser evidence beats guessing at the correspondence.
        return lines

    detections: list[tuple[Any, Any, Any]] = []
    for line, line_words in zip(lines, words, strict=True):
        text = str(line[0])
        if _has_arabic(text) or not line_words:
            detections.append(line)
            continue
        detections.extend(tuple(word) for word in line_words)
    return detections


def _installed_version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("rapidocr")
    except PackageNotFoundError:  # pragma: no cover - installed by definition here
        return "unknown"
