"""Application configuration.

All external configuration enters the process through this module. Nothing else
reads ``os.environ`` directly, so the full set of knobs is discoverable in one
place and every value is validated before use.
"""

from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# backend/docsight/config.py -> backend/docsight -> backend -> repo root
REPO_ROOT = Path(__file__).resolve().parents[2]

Environment = Literal["development", "production"]
OcrProviderName = Literal["oracle", "easyocr", "rapidocr", "tesseract"]
OcrDevice = Literal["auto", "cpu", "cuda"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    """Validated application settings, sourced from environment and ``.env``."""

    model_config = SettingsConfigDict(
        env_prefix="DOCSIGHT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    # --- Application ---
    env: Environment = "development"
    log_level: LogLevel = "INFO"
    log_json: bool = True

    # --- Storage ---
    storage_root: Path = Path("./storage")

    # --- Fonts (synthetic generation only) ---
    # OFL fonts fetched by `python -m synthetic.fonts`. Not committed; the path
    # is anchored to the repo root so it resolves the same from any cwd.
    fonts_dir: Path = REPO_ROOT / "data" / "fonts"

    # --- Upload limits ---
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    # A small PDF can declare thousands of pages. At ~28 s/page that is a
    # denial-of-service by arithmetic, so page count is capped independently
    # of file size.
    max_pdf_pages: int = Field(default=20, gt=0)

    # --- Rendering ---
    # 150 DPI measured as both faster and more accurate than 200 DPI on this
    # stack; see docs/environment-report.md C2.
    render_dpi: int = Field(default=150, ge=72, le=600)

    # --- OCR ---
    ocr_provider: OcrProviderName = "oracle"
    ocr_languages: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["ar", "en"])
    ocr_device: OcrDevice = "auto"
    ocr_model_dir: Path = Path("./models/easyocr")
    oracle_ground_truth_dir: Path = REPO_ROOT / "data" / "synthetic" / "dev"
    """Where the ``oracle`` provider looks for generator ground truth.

    Only meaningful when ``ocr_provider`` is ``oracle``; real providers ignore
    it. Anchored to the repo root so it resolves the same from any cwd."""

    # --- Processing ---
    processing_timeout_seconds: float = Field(default=120.0, gt=0)
    worker_poll_interval_seconds: float = Field(default=1.0, gt=0)

    # --- Review ---
    # Provisional. OCR confidence is not calibrated (docs/environment-report.md
    # C3), so this must be tuned against measured review precision/recall rather
    # than chosen by intuition.
    review_confidence_threshold: float = Field(default=0.75, ge=0.0, le=1.0)

    # --- Database ---
    database_url: str = "sqlite+pysqlite:///./docsight.sqlite3"

    # --- API ---
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"]
    )

    @field_validator("ocr_languages", "cors_origins", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        """Accept ``a,b,c`` from the environment.

        ``NoDecode`` disables pydantic-settings' default JSON parsing for these
        fields so that plain comma-separated values work, which is what a
        ``.env`` file naturally contains.
        """
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("ocr_languages")
    @classmethod
    def _require_languages(cls, value: list[str]) -> list[str]:
        if not value:
            raise ValueError("at least one OCR language is required")
        return value

    @property
    def storage_root_resolved(self) -> Path:
        """Absolute storage root.

        Every filesystem write is asserted to resolve underneath this path, so
        it is resolved exactly once here rather than at each call site.
        """
        return self.storage_root.resolve()

    @property
    def is_production(self) -> bool:
        return self.env == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings singleton.

    Cached so that ``.env`` is read once. Tests clear the cache via
    :func:`reset_settings_cache`.
    """
    return Settings()


def reset_settings_cache() -> None:
    """Clear the settings cache. For tests that manipulate the environment."""
    get_settings.cache_clear()


def ensure_utf8_stdio() -> None:
    """Force UTF-8 on stdout/stderr.

    The Windows console defaults to cp1252, which raises ``UnicodeEncodeError``
    on any Arabic output. Verified during environment probing
    (docs/environment-report.md C4). Every entry point calls this first.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")
