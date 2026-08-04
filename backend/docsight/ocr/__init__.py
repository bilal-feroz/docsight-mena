"""OCR providers behind one interface.

Selected by ``DOCSIGHT_OCR_PROVIDER``. The default is ``oracle`` so that tests
and CI never download models; the application sets ``easyocr``.
"""

from __future__ import annotations

from pathlib import Path

from docsight.config import Settings, get_settings
from docsight.ocr.base import OcrError, OcrProvider
from docsight.ocr.oracle import OracleOcrProvider

__all__ = [
    "OcrError",
    "OcrProvider",
    "OracleOcrProvider",
    "build_provider",
]


def build_provider(
    settings: Settings | None = None, *, ground_truth_dir: Path | None = None
) -> OcrProvider:
    """Construct the configured OCR provider.

    The EasyOCR import is deliberately deferred to inside the branch: torch is an
    optional dependency, and a default install that only uses the oracle provider
    must not require a 1.2 GB deep-learning stack to be importable.
    """
    resolved = settings or get_settings()

    if resolved.ocr_provider == "oracle":
        return OracleOcrProvider(ground_truth_dir)

    if resolved.ocr_provider == "easyocr":
        from docsight.ocr.easyocr_provider import EasyOcrProvider

        return EasyOcrProvider(
            languages=resolved.ocr_languages,
            device=resolved.ocr_device,
            model_dir=resolved.ocr_model_dir,
        )

    raise OcrError(
        resolved.ocr_provider,
        f"provider {resolved.ocr_provider!r} is not implemented",
    )
