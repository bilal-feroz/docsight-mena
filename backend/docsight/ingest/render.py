"""Rasterise uploads into page images.

PDFs go through pdfium in **render-only** mode: pages become bitmaps and nothing
else is touched. No embedded files, no JavaScript, no form actions, no external
references. pdfium is Chrome's PDF engine and is continuously fuzzed by
OSS-Fuzz, which is the strongest position available for parsing untrusted PDFs
(ADR-0002).

There is deliberately **no PDF text-layer extraction** in v0.1. Everything goes
through OCR, so scanned and digital PDFs share one code path and one whole class
of parser interaction is removed.

Residual risk, documented rather than hidden: pdfium is a large C++ codebase
parsing untrusted input in the worker process, unsandboxed. See docs/security.md.
"""

from __future__ import annotations

import io

import pypdfium2 as pdfium
from PIL import Image

from docsight.ingest.validation import UploadRejectedError, ValidatedUpload
from docsight.pages import PageImage

# Pillow's decompression-bomb guard stays at its default; exceeding it raises
# rather than allocating. Render DPI is fixed by config so page dimensions can
# never be driven by attacker-controlled scaling.
_PDF_POINTS_PER_INCH = 72.0


def render_upload(
    upload: ValidatedUpload,
    *,
    dpi: int,
    max_pages: int,
    document_id: str | None = None,
) -> list[PageImage]:
    """Render an upload to one or more page images."""
    if upload.is_pdf:
        return _render_pdf(upload, dpi=dpi, max_pages=max_pages, document_id=document_id)
    return [_load_image(upload, document_id=document_id)]


def _render_pdf(
    upload: ValidatedUpload, *, dpi: int, max_pages: int, document_id: str | None
) -> list[PageImage]:
    try:
        document = pdfium.PdfDocument(upload.content)
    except Exception as exc:
        # pdfium raises a variety of types on malformed input. Re-raised with a
        # safe, actionable message; the original is chained for the logs.
        raise UploadRejectedError("unreadable_pdf", "The PDF could not be opened.") from exc

    try:
        page_count = len(document)
        if page_count == 0:
            raise UploadRejectedError("empty_pdf", "The PDF contains no pages.")

        # A small PDF can declare thousands of pages. At seconds per page that
        # is a denial of service by arithmetic, so the cap is independent of
        # file size.
        if page_count > max_pages:
            raise UploadRejectedError(
                "too_many_pages",
                f"The PDF has {page_count} pages; the maximum is {max_pages}.",
            )

        scale = dpi / _PDF_POINTS_PER_INCH
        pages: list[PageImage] = []
        for index in range(page_count):
            page = document[index]
            bitmap = page.render(scale=scale)
            pages.append(
                PageImage(
                    image=bitmap.to_pil().convert("RGB"),
                    page_number=index + 1,
                    source_id=document_id,
                )
            )
        return pages
    finally:
        document.close()


def _load_image(upload: ValidatedUpload, *, document_id: str | None) -> PageImage:
    try:
        with Image.open(io.BytesIO(upload.content)) as opened:
            # EXIF orientation is applied here rather than in the preprocessing
            # stage: it is metadata the decoder owns, and honouring it later
            # would mean boxes were computed against an un-rotated frame.
            from PIL import ImageOps

            image = ImageOps.exif_transpose(opened) or opened
            converted = image.convert("RGB")
    except UploadRejectedError:
        raise
    except Exception as exc:
        raise UploadRejectedError("unreadable_image", "The image could not be decoded.") from exc

    return PageImage(image=converted, page_number=1, source_id=document_id)


def page_count_of(upload: ValidatedUpload) -> int:
    """Page count without rendering. Used to reject oversize PDFs early."""
    if not upload.is_pdf:
        return 1
    try:
        document = pdfium.PdfDocument(upload.content)
    except Exception as exc:
        raise UploadRejectedError("unreadable_pdf", "The PDF could not be opened.") from exc
    try:
        return len(document)
    finally:
        document.close()
