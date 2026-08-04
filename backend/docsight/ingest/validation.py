"""Upload validation.

The threat model for v0.1 is *a malicious file*, not a malicious user: this is a
single-user local tool with no authentication (docs/security.md). The user
chooses what to upload; the file may still be hostile.

Three independent checks must all pass — extension, content sniffing, and size —
and the size check streams rather than buffering, because reading a file into
memory before measuring it is itself the denial-of-service.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePosixPath


class MediaType(StrEnum):
    PDF = "application/pdf"
    PNG = "image/png"
    JPEG = "image/jpeg"


# Allowlist, never a denylist: an unknown extension is rejected by default.
ALLOWED_EXTENSIONS: dict[str, MediaType] = {
    ".pdf": MediaType.PDF,
    ".png": MediaType.PNG,
    ".jpg": MediaType.JPEG,
    ".jpeg": MediaType.JPEG,
}

# Leading bytes that identify each accepted format. The client-supplied
# Content-Type is a hint and is never trusted.
_MAGIC: tuple[tuple[bytes, MediaType], ...] = (
    (b"%PDF-", MediaType.PDF),
    (b"\x89PNG\r\n\x1a\n", MediaType.PNG),
    (b"\xff\xd8\xff", MediaType.JPEG),
)

MAGIC_PREFIX_BYTES = max(len(prefix) for prefix, _ in _MAGIC)


class UploadRejectedError(Exception):
    """An upload failed validation.

    ``code`` is a stable machine-readable reason; ``message`` is safe to show a
    user and never echoes file content or server paths.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ValidatedUpload:
    """An accepted upload, held in memory."""

    content: bytes
    media_type: MediaType
    original_filename: str
    """Kept for display only. It is never used to build a storage path."""

    @property
    def size_bytes(self) -> int:
        return len(self.content)

    @property
    def extension(self) -> str:
        return {
            MediaType.PDF: ".pdf",
            MediaType.PNG: ".png",
            MediaType.JPEG: ".jpg",
        }[self.media_type]

    @property
    def is_pdf(self) -> bool:
        return self.media_type == MediaType.PDF


def extension_of(filename: str) -> str:
    """Lowercase extension of a client-supplied filename.

    ``PurePosixPath`` normalises separators so ``..\\evil.pdf`` and
    ``../evil.pdf`` both yield ``.pdf``. The name is never used as a path — this
    only reads the suffix — but it is parsed defensively regardless.
    """
    return PurePosixPath(filename.replace("\\", "/")).suffix.lower()


def sniff_media_type(head: bytes) -> MediaType | None:
    """Identify a file from its leading bytes, or ``None`` if unrecognised."""
    for prefix, media_type in _MAGIC:
        if head.startswith(prefix):
            return media_type
    return None


def read_limited(chunks: Iterable[bytes], *, max_bytes: int) -> bytes:
    """Read a stream, aborting as soon as it exceeds ``max_bytes``.

    Aborting mid-stream is the point. Reading everything and then checking
    ``len()`` means an attacker's 4 GB upload is already resident before the
    limit is consulted.
    """
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")

    buffer = bytearray()
    for chunk in chunks:
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            raise UploadRejectedError(
                "file_too_large",
                f"File exceeds the maximum upload size of {max_bytes} bytes.",
            )
    return bytes(buffer)


def validate_upload(
    chunks: Iterable[bytes] | Iterator[bytes],
    *,
    filename: str,
    max_bytes: int,
) -> ValidatedUpload:
    """Validate an upload stream and return it, or raise :class:`UploadRejectedError`.

    Order matters: the extension is checked before any bytes are read, so an
    obviously-wrong file is rejected without transferring it.
    """
    extension = extension_of(filename)
    if extension not in ALLOWED_EXTENSIONS:
        raise UploadRejectedError(
            "unsupported_media_type",
            "Only PDF, PNG and JPEG files are accepted.",
        )

    content = read_limited(chunks, max_bytes=max_bytes)
    if not content:
        raise UploadRejectedError("empty_file", "The uploaded file is empty.")

    sniffed = sniff_media_type(content[:MAGIC_PREFIX_BYTES])
    if sniffed is None:
        raise UploadRejectedError(
            "unrecognised_content",
            "The file contents are not a valid PDF, PNG or JPEG.",
        )

    # The declared extension and the actual bytes must agree. A .png that is
    # really a PDF is either a mistake or an attempt to reach a different parser
    # than the one the extension implies.
    if sniffed != ALLOWED_EXTENSIONS[extension]:
        raise UploadRejectedError(
            "content_mismatch",
            "The file contents do not match its extension.",
        )

    return ValidatedUpload(
        content=content,
        media_type=sniffed,
        original_filename=filename,
    )
