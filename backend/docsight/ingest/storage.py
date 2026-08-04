"""Document storage on the local filesystem.

The client filename is **never** used to build a path. Storage names are
server-generated ULIDs, and every resolved path is asserted to lie under the
configured root before any read or write.

Both guards are kept even though either alone would be sufficient today: the
ULID rule prevents traversal reaching the filesystem at all, and the containment
assertion catches it if some future code path starts deriving names from input.
"""

from __future__ import annotations

from pathlib import Path

from ulid import ULID

from docsight.ingest.validation import ValidatedUpload


class StoragePathError(ValueError):
    """A path escaped the storage root."""


class DocumentStorage:
    """Stores original uploads and rendered page images."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def ensure_ready(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)

    # -- path safety -------------------------------------------------------

    def _resolve(self, *parts: str) -> Path:
        """Resolve a path under the root, refusing anything that escapes it."""
        candidate = self.root.joinpath(*parts).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise StoragePathError("resolved path escapes the storage root")
        return candidate

    def document_dir(self, document_id: str) -> Path:
        _assert_safe_id(document_id)
        return self._resolve(document_id)

    def original_path(self, document_id: str, extension: str) -> Path:
        _assert_safe_id(document_id)
        if not extension.startswith(".") or "/" in extension or "\\" in extension:
            raise StoragePathError(f"unsafe extension: {extension!r}")
        return self._resolve(document_id, f"original{extension}")

    def page_path(self, document_id: str, page_number: int) -> Path:
        _assert_safe_id(document_id)
        if page_number < 1:
            raise StoragePathError("page numbers are 1-based")
        return self._resolve(document_id, f"page-{page_number:04d}.png")

    # -- writing -----------------------------------------------------------

    def save_original(self, document_id: str, upload: ValidatedUpload) -> Path:
        destination = self.original_path(document_id, upload.extension)
        destination.parent.mkdir(parents=True, exist_ok=True)
        # Write-then-rename, so a crash mid-write never leaves a truncated file
        # that later fails deep inside the PDF parser.
        temporary = destination.with_suffix(destination.suffix + ".part")
        temporary.write_bytes(upload.content)
        temporary.replace(destination)
        return destination

    def delete_document(self, document_id: str) -> None:
        """Remove a document's directory. Used by cleanup, not by the API."""
        directory = self.document_dir(document_id)
        if not directory.is_dir():
            return
        for child in sorted(directory.iterdir(), reverse=True):
            if child.is_file():
                child.unlink()
        directory.rmdir()


def new_document_id() -> str:
    """A fresh ULID.

    Lexicographically sortable by creation time, so listing a directory yields
    documents in order without consulting the database, and no sequence or
    cross-database identity semantics are involved (ADR-0007).
    """
    return str(ULID())


def _assert_safe_id(document_id: str) -> None:
    """Reject anything that is not a plain identifier.

    Defence in depth: ids come from :func:`new_document_id`, but they also
    arrive from URL path parameters, so they are re-validated here rather than
    trusted because "they should be" ULIDs.
    """
    if not document_id or len(document_id) > 64:
        raise StoragePathError("document id has an implausible length")
    if not document_id.replace("-", "").isalnum():
        raise StoragePathError(f"document id is not a plain identifier: {document_id!r}")
