"""OFL font registry and fetcher.

The development machine has Arial, Tahoma, Segoe UI and Times New Roman, all
Arabic-capable and all **proprietary Monotype/Microsoft fonts that cannot be
redistributed** or baked into a container image. They are usable for local
probing only and are deliberately not referenced here.

Everything below is SIL Open Font License 1.1, which permits redistribution and
commercial use provided the font is not sold on its own. Fonts are fetched
rather than committed to keep the repository small — a courtesy, not a licence
requirement.

Run:

    python -m synthetic.fonts
"""

from __future__ import annotations

import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from docsight.config import ensure_utf8_stdio, get_settings

_USER_AGENT = "docsight-mena-font-fetcher"
_TIMEOUT_SECONDS = 60


@dataclass(frozen=True)
class FontSpec:
    """A downloadable OFL font."""

    name: str
    filename: str
    url: str
    supports_arabic: bool
    supports_latin: bool

    def path(self, fonts_dir: Path) -> Path:
        return fonts_dir / self.filename


# Fonts used to generate the development corpus.
DEV_FONTS: tuple[FontSpec, ...] = (
    FontSpec(
        name="Noto Naskh Arabic",
        filename="NotoNaskhArabic-Regular.ttf",
        url="https://github.com/google/fonts/raw/main/ofl/notonaskharabic/NotoNaskhArabic%5Bwght%5D.ttf",
        supports_arabic=True,
        supports_latin=True,
    ),
    FontSpec(
        name="Amiri",
        filename="Amiri-Regular.ttf",
        url="https://github.com/google/fonts/raw/main/ofl/amiri/Amiri-Regular.ttf",
        supports_arabic=True,
        supports_latin=True,
    ),
    FontSpec(
        name="Cairo",
        filename="Cairo-Regular.ttf",
        url="https://github.com/google/fonts/raw/main/ofl/cairo/Cairo%5Bslnt,wght%5D.ttf",
        supports_arabic=True,
        supports_latin=True,
    ),
)

# Held out from development and used only for the evaluation corpus.
#
# This is the main defence against the central integrity risk of a
# synthetic-only benchmark: without a held-out typeface the evaluation measures
# how well the system reads its own renderer. See docs/data-strategy.md.
EVAL_FONTS: tuple[FontSpec, ...] = (
    FontSpec(
        name="Scheherazade New",
        filename="ScheherazadeNew-Regular.ttf",
        url="https://github.com/google/fonts/raw/main/ofl/scheherazadenew/ScheherazadeNew-Regular.ttf",
        supports_arabic=True,
        supports_latin=True,
    ),
)

ALL_FONTS: tuple[FontSpec, ...] = DEV_FONTS + EVAL_FONTS


class FontsMissingError(RuntimeError):
    """Raised when a required font has not been fetched."""


def fonts_dir() -> Path:
    return get_settings().fonts_dir


def missing_fonts(specs: tuple[FontSpec, ...] = ALL_FONTS) -> list[FontSpec]:
    directory = fonts_dir()
    return [spec for spec in specs if not spec.path(directory).is_file()]


def require_fonts(specs: tuple[FontSpec, ...] = ALL_FONTS) -> None:
    """Raise with actionable guidance when fonts are absent."""
    missing = missing_fonts(specs)
    if missing:
        names = ", ".join(spec.filename for spec in missing)
        raise FontsMissingError(
            f"missing font files: {names}. Run `python -m synthetic.fonts` to fetch them."
        )


def fetch_font(spec: FontSpec, directory: Path, *, force: bool = False) -> Path:
    """Download one font. Returns its path; no-op when already present."""
    destination = spec.path(directory)
    if destination.is_file() and not force:
        return destination

    directory.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(spec.url, headers={"User-Agent": _USER_AGENT})
    with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
        payload = response.read()

    if not payload.startswith((b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf")):
        raise RuntimeError(f"{spec.url} did not return a TrueType/OpenType font")

    # Write to a temporary name and rename, so an interrupted download never
    # leaves a truncated font that later fails deep inside the renderer.
    temporary = destination.with_suffix(destination.suffix + ".part")
    temporary.write_bytes(payload)
    temporary.replace(destination)
    return destination


def fetch_all(*, force: bool = False) -> list[Path]:
    directory = fonts_dir()
    return [fetch_font(spec, directory, force=force) for spec in ALL_FONTS]


def main() -> int:
    ensure_utf8_stdio()
    directory = fonts_dir()
    print(f"Fetching {len(ALL_FONTS)} OFL fonts into {directory}")
    for spec in ALL_FONTS:
        path = fetch_font(spec, directory)
        size_kb = path.stat().st_size / 1024
        print(f"  {spec.name:<22} {path.name:<32} {size_kb:>8.1f} KB")
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
