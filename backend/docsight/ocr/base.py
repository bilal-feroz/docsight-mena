"""The OCR provider contract.

Every provider must satisfy two properties that the rest of the pipeline relies
on and cannot verify for itself:

1. **Logical order.** ``OcrToken.text`` is in logical order and standard
   Unicode — never visual order, never Arabic Presentation Forms. This cannot be
   repaired downstream: NFKC folds presentation forms but does not undo bidi
   reordering, so visual-order text normalizes into valid Arabic codepoints in
   reversed order (ADR-0006). Adapters convert; the pipeline does not.

2. **Own-frame coordinates.** Boxes are in the coordinate frame of the
   ``PageImage`` handed to :meth:`OcrProvider.read_page`, top-left origin.

Both are asserted by :func:`docsight.ocr.contract.assert_provider_contract`,
which every provider's test suite runs.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from docsight.pages import PageImage
from docsight.schemas.ocr import OcrPage


@runtime_checkable
class OcrProvider(Protocol):
    """Reads text, positions and confidences from a page image."""

    name: str

    def warmup(self) -> None:
        """Load models and allocate resources.

        Called once at worker start, never per request. A real provider's first
        model construction was measured at 36 s including download
        (docs/environment-report.md C2); paying that inside a request would
        blow every timeout.
        """
        ...

    def read_page(self, page: PageImage) -> OcrPage:
        """Recognise one page."""
        ...


class OcrError(RuntimeError):
    """Raised when a provider cannot process a page.

    Carries the provider name so a failure is attributable without reading logs.
    """

    def __init__(self, provider: str, message: str) -> None:
        super().__init__(f"[{provider}] {message}")
        self.provider = provider
