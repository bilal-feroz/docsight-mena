"""Tests for upload validation, storage safety, rendering and orientation.

The threat model is a malicious *file* (docs/security.md), so these tests are
mostly adversarial: wrong magic bytes, traversal attempts, oversize streams and
page-count bombs.
"""

from __future__ import annotations

import io
from collections.abc import Iterator
from pathlib import Path

import pytest
from PIL import Image

from docsight.ingest import (
    DocumentStorage,
    MediaType,
    UploadRejectedError,
    ValidatedUpload,
    new_document_id,
    page_count_of,
    render_upload,
    validate_upload,
)
from docsight.ingest.storage import StoragePathError
from docsight.ingest.validation import extension_of, read_limited, sniff_media_type
from docsight.pages import PageImage
from docsight.preprocess import correct_orientation, detect_orientation
from docsight.schemas.enums import Language
from synthetic.fonts import DEV_FONTS, FontsMissingError, require_fonts
from synthetic.generate import generate_document

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


@pytest.fixture(scope="session", autouse=True)
def _require_fonts() -> None:
    try:
        require_fonts(DEV_FONTS)
    except FontsMissingError as exc:
        pytest.skip(str(exc))


def _png_bytes(width: int = 40, height: int = 30, colour: str = "white") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(buffer, format="PNG")
    return buffer.getvalue()


def _jpeg_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30), "white").save(buffer, format="JPEG")
    return buffer.getvalue()


def _pdf_bytes(pages: int = 1) -> bytes:
    buffer = io.BytesIO()
    images = [Image.new("RGB", (300, 400), "white") for _ in range(pages)]
    images[0].save(buffer, format="PDF", save_all=True, append_images=images[1:])
    return buffer.getvalue()


def _stream(payload: bytes, *, chunk: int = 8) -> Iterator[bytes]:
    for start in range(0, len(payload), chunk):
        yield payload[start : start + chunk]


class TestExtensionAllowlist:
    @pytest.mark.parametrize(
        ("filename", "expected"),
        [
            ("invoice.pdf", ".pdf"),
            ("INVOICE.PDF", ".pdf"),
            ("scan.JPEG", ".jpeg"),
            ("../../etc/passwd.png", ".png"),
            (r"..\..\windows\system32\x.png", ".png"),
        ],
    )
    def test_extension_parsing_is_defensive(self, filename: str, expected: str) -> None:
        assert extension_of(filename) == expected

    @pytest.mark.parametrize(
        "filename",
        ["invoice.exe", "invoice.svg", "invoice.tiff", "invoice", "invoice.pdf.exe"],
    )
    def test_disallowed_extensions_rejected(self, filename: str) -> None:
        with pytest.raises(UploadRejectedError) as excinfo:
            validate_upload(_stream(_png_bytes()), filename=filename, max_bytes=1_000_000)
        assert excinfo.value.code == "unsupported_media_type"

    def test_rejection_happens_before_reading_the_stream(self) -> None:
        """An obviously-wrong file must not be transferred at all."""
        consumed = False

        def _tracked() -> Iterator[bytes]:
            nonlocal consumed
            consumed = True
            yield b"x"

        with pytest.raises(UploadRejectedError):
            validate_upload(_tracked(), filename="bad.exe", max_bytes=1_000_000)
        assert not consumed


class TestContentSniffing:
    @pytest.mark.parametrize(
        ("payload", "expected"),
        [
            (b"%PDF-1.7 rest", MediaType.PDF),
            (PNG_MAGIC + b"rest", MediaType.PNG),
            (b"\xff\xd8\xff\xe0rest", MediaType.JPEG),
        ],
    )
    def test_recognised(self, payload: bytes, expected: MediaType) -> None:
        assert sniff_media_type(payload) == expected

    @pytest.mark.parametrize("payload", [b"GIF89a", b"<?xml ", b"MZ\x90\x00", b""])
    def test_unrecognised(self, payload: bytes) -> None:
        assert sniff_media_type(payload) is None

    def test_content_type_header_is_not_trusted(self) -> None:
        """A .png that is really a PDF reaches a different parser than the
        extension implies, so the mismatch is rejected."""
        with pytest.raises(UploadRejectedError) as excinfo:
            validate_upload(_stream(_pdf_bytes()), filename="x.png", max_bytes=1_000_000)
        assert excinfo.value.code == "content_mismatch"

    def test_garbage_with_a_valid_extension_rejected(self) -> None:
        with pytest.raises(UploadRejectedError) as excinfo:
            validate_upload(_stream(b"not a real file"), filename="x.pdf", max_bytes=1_000_000)
        assert excinfo.value.code == "unrecognised_content"

    def test_empty_file_rejected(self) -> None:
        with pytest.raises(UploadRejectedError) as excinfo:
            validate_upload(iter([]), filename="x.png", max_bytes=1_000_000)
        assert excinfo.value.code == "empty_file"


class TestSizeLimit:
    def test_oversize_aborts_mid_stream(self) -> None:
        """Reading everything then checking len() means the attacker's payload
        is already resident. The read must stop at the limit."""
        read_chunks = 0

        def _huge() -> Iterator[bytes]:
            nonlocal read_chunks
            for _ in range(1000):
                read_chunks += 1
                yield b"x" * 100

        with pytest.raises(UploadRejectedError) as excinfo:
            read_limited(_huge(), max_bytes=500)

        assert excinfo.value.code == "file_too_large"
        assert read_chunks < 20, "stream was consumed well past the limit"

    def test_exactly_at_the_limit_is_accepted(self) -> None:
        assert read_limited(_stream(b"x" * 100), max_bytes=100) == b"x" * 100

    def test_one_byte_over_is_rejected(self) -> None:
        with pytest.raises(UploadRejectedError):
            read_limited(_stream(b"x" * 101), max_bytes=100)

    def test_upload_size_limit_enforced(self) -> None:
        with pytest.raises(UploadRejectedError) as excinfo:
            validate_upload(_stream(_png_bytes(400, 400)), filename="x.png", max_bytes=64)
        assert excinfo.value.code == "file_too_large"


class TestValidUploads:
    @pytest.mark.parametrize(
        ("payload_factory", "filename", "media_type"),
        [
            (_png_bytes, "invoice.png", MediaType.PNG),
            (_jpeg_bytes, "invoice.jpg", MediaType.JPEG),
            (_pdf_bytes, "invoice.pdf", MediaType.PDF),
        ],
    )
    def test_accepted(self, payload_factory: object, filename: str, media_type: MediaType) -> None:
        payload = payload_factory()  # type: ignore[operator]
        upload = validate_upload(_stream(payload), filename=filename, max_bytes=1_000_000)
        assert upload.media_type == media_type
        assert upload.size_bytes == len(payload)
        assert upload.original_filename == filename


class TestStoragePathSafety:
    @pytest.fixture
    def storage(self, tmp_path: Path) -> DocumentStorage:
        store = DocumentStorage(tmp_path / "storage")
        store.ensure_ready()
        return store

    @pytest.mark.parametrize(
        "document_id",
        ["../escape", "..", "a/b", "a\\b", "", "x" * 100, "../../etc/passwd", "a;b"],
    )
    def test_traversal_ids_rejected(self, storage: DocumentStorage, document_id: str) -> None:
        with pytest.raises(StoragePathError):
            storage.document_dir(document_id)

    def test_generated_ids_are_accepted(self, storage: DocumentStorage) -> None:
        document_id = new_document_id()
        assert storage.document_dir(document_id).parent == storage.root

    def test_ids_are_sortable_by_creation_time(self) -> None:
        """ULIDs sort lexicographically by time, so directory listings are
        chronological without consulting the database."""
        first, second = new_document_id(), new_document_id()
        assert first < second

    @pytest.mark.parametrize("extension", ["../x", "/etc/x", "png", ".png/../..", ".p\\n"])
    def test_unsafe_extensions_rejected(self, storage: DocumentStorage, extension: str) -> None:
        with pytest.raises(StoragePathError):
            storage.original_path(new_document_id(), extension)

    def test_saved_file_lands_under_the_root(self, storage: DocumentStorage) -> None:
        upload = ValidatedUpload(
            content=_png_bytes(), media_type=MediaType.PNG, original_filename="../../evil.png"
        )
        document_id = new_document_id()
        path = storage.save_original(document_id, upload)

        assert storage.root in path.parents
        assert path.read_bytes() == upload.content
        # The client filename is stored for display only and never reaches disk.
        assert "evil" not in str(path)

    def test_page_numbers_are_one_based(self, storage: DocumentStorage) -> None:
        with pytest.raises(StoragePathError):
            storage.page_path(new_document_id(), 0)

    def test_delete_removes_the_directory(self, storage: DocumentStorage) -> None:
        upload = ValidatedUpload(
            content=_png_bytes(), media_type=MediaType.PNG, original_filename="a.png"
        )
        document_id = new_document_id()
        storage.save_original(document_id, upload)
        storage.delete_document(document_id)
        assert not storage.document_dir(document_id).exists()


class TestRendering:
    def test_png_renders_to_one_page(self) -> None:
        upload = validate_upload(
            _stream(_png_bytes(120, 80)), filename="x.png", max_bytes=1_000_000
        )
        pages = render_upload(upload, dpi=150, max_pages=20, document_id="doc-1")
        assert len(pages) == 1
        assert pages[0].size == (120, 80)
        assert pages[0].page_number == 1
        assert pages[0].source_id == "doc-1"

    def test_pdf_renders_every_page(self) -> None:
        upload = validate_upload(_stream(_pdf_bytes(3)), filename="x.pdf", max_bytes=5_000_000)
        pages = render_upload(upload, dpi=150, max_pages=20)
        assert [page.page_number for page in pages] == [1, 2, 3]

    def test_dpi_controls_output_size(self) -> None:
        """Render scale comes from config, never from the file, so page
        dimensions cannot be driven by attacker-controlled scaling."""
        upload = validate_upload(_stream(_pdf_bytes(1)), filename="x.pdf", max_bytes=5_000_000)
        low = render_upload(upload, dpi=72, max_pages=20)[0]
        high = render_upload(upload, dpi=144, max_pages=20)[0]
        assert high.width > low.width * 1.8

    def test_page_count_cap_enforced(self) -> None:
        """A small PDF can declare many pages; at seconds per page that is a
        denial of service by arithmetic."""
        upload = validate_upload(_stream(_pdf_bytes(6)), filename="x.pdf", max_bytes=5_000_000)
        with pytest.raises(UploadRejectedError) as excinfo:
            render_upload(upload, dpi=150, max_pages=3)
        assert excinfo.value.code == "too_many_pages"

    def test_page_count_without_rendering(self) -> None:
        upload = validate_upload(_stream(_pdf_bytes(4)), filename="x.pdf", max_bytes=5_000_000)
        assert page_count_of(upload) == 4

    def test_malformed_pdf_gives_a_safe_error(self) -> None:
        """pdfium raises assorted types on malformed input; the client must see
        a stable code and a message with no internals in it."""
        upload = ValidatedUpload(
            content=b"%PDF-1.7\nnot actually a pdf",
            media_type=MediaType.PDF,
            original_filename="x.pdf",
        )
        with pytest.raises(UploadRejectedError) as excinfo:
            render_upload(upload, dpi=150, max_pages=20)
        assert excinfo.value.code in {"unreadable_pdf", "empty_pdf"}
        assert "pdfium" not in excinfo.value.message.lower()

    def test_rendered_pdf_is_readable_by_pillow(self) -> None:
        upload = validate_upload(_stream(_pdf_bytes(1)), filename="x.pdf", max_bytes=5_000_000)
        page = render_upload(upload, dpi=150, max_pages=20)[0]
        assert page.image.mode == "RGB"
        assert page.width > 0
        assert page.height > 0


class TestOrientation:
    def test_upright_invoice_needs_no_rotation(self) -> None:
        document = generate_document(42, language=Language.EN)
        result = detect_orientation(document.image)
        assert result.rotation == 0

    @pytest.mark.parametrize("language", [Language.EN, Language.AR, Language.MIXED])
    def test_upright_detection_is_script_agnostic(self, language: Language) -> None:
        """The projection signal must not depend on the script; Arabic pages
        must not be mistaken for rotated ones."""
        document = generate_document(43, language=language)
        assert detect_orientation(document.image).rotation == 0

    @pytest.mark.parametrize("language", [Language.EN, Language.AR])
    def test_quarter_turned_page_is_detected(self, language: Language) -> None:
        document = generate_document(42, language=language)
        turned = document.image.rotate(90, expand=True, fillcolor=(255, 255, 255))
        assert detect_orientation(turned).rotation == 90

    def test_correction_restores_the_original_dimensions(self) -> None:
        document = generate_document(42, language=Language.EN)
        turned = document.image.rotate(-90, expand=True, fillcolor=(255, 255, 255))
        page = PageImage(image=turned, page_number=1, source_id="doc-1")

        corrected, result = correct_orientation(page)

        assert result.rotation == 90
        assert corrected.size == document.image.size
        assert corrected.rotation_applied == 90
        assert corrected.source_id == "doc-1"

    def test_correction_is_a_noop_when_upright(self) -> None:
        document = generate_document(42, language=Language.EN)
        page = PageImage(image=document.image, page_number=1)
        corrected, result = correct_orientation(page)
        assert corrected is page
        assert result.rotation == 0

    def test_blank_page_is_left_alone(self) -> None:
        """No signal means no confident answer, and rotating a correct page is
        worse than leaving a rotated one."""
        blank = Image.new("RGB", (400, 500), "white")
        result = detect_orientation(blank)
        assert result.rotation == 0
        assert result.confidence == 0.0

    def test_the_180_degree_limitation_is_reported(self) -> None:
        """An upside-down page has an identical projection profile, so the
        limitation is surfaced rather than hidden."""
        document = generate_document(42, language=Language.EN)
        turned = document.image.rotate(90, expand=True, fillcolor=(255, 255, 255))
        result = detect_orientation(turned)
        assert any("180" in note for note in result.notes)
