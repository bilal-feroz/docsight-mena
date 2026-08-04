"""Tests for application configuration."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from docsight.config import Settings, get_settings, reset_settings_cache


class TestDefaults:
    def test_render_dpi_default_is_150(self, settings: Settings) -> None:
        """150 DPI was measured as faster *and* more accurate than 200.

        See docs/environment-report.md C2. If this default changes, the latency
        and accuracy figures in the evaluation report no longer apply.
        """
        assert settings.render_dpi == 150

    def test_default_ocr_provider_needs_no_model_download(self, settings: Settings) -> None:
        """The default must run without downloading models, so CI stays fast."""
        assert settings.ocr_provider == "oracle"

    def test_default_languages(self, settings: Settings) -> None:
        assert settings.ocr_languages == ["ar", "en"]

    def test_storage_root_resolved_is_absolute(self, settings: Settings) -> None:
        assert settings.storage_root_resolved.is_absolute()

    def test_is_production_false_by_default(self, settings: Settings) -> None:
        assert settings.is_production is False


class TestCsvParsing:
    """Environment variables are plain comma-separated, not JSON."""

    def test_languages_from_csv(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("DOCSIGHT_OCR_LANGUAGES", "ar,en,fr")
        assert Settings().ocr_languages == ["ar", "en", "fr"]

    def test_languages_csv_tolerates_whitespace(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("DOCSIGHT_OCR_LANGUAGES", " ar , en ")
        assert Settings().ocr_languages == ["ar", "en"]

    def test_cors_origins_from_csv(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("DOCSIGHT_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
        assert Settings().cors_origins == [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ]

    def test_empty_language_list_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("DOCSIGHT_OCR_LANGUAGES", "  ,  ")
        with pytest.raises(ValidationError):
            Settings()


class TestValidation:
    @pytest.mark.parametrize(
        ("key", "value"),
        [
            ("DOCSIGHT_MAX_UPLOAD_BYTES", "0"),
            ("DOCSIGHT_MAX_PDF_PAGES", "0"),
            ("DOCSIGHT_RENDER_DPI", "10"),
            ("DOCSIGHT_RENDER_DPI", "5000"),
            ("DOCSIGHT_PROCESSING_TIMEOUT_SECONDS", "0"),
            ("DOCSIGHT_REVIEW_CONFIDENCE_THRESHOLD", "1.5"),
            ("DOCSIGHT_REVIEW_CONFIDENCE_THRESHOLD", "-0.1"),
            ("DOCSIGHT_OCR_PROVIDER", "gpt-vision"),
            ("DOCSIGHT_OCR_DEVICE", "tpu"),
            ("DOCSIGHT_ENV", "staging"),
            ("DOCSIGHT_LOG_LEVEL", "TRACE"),
        ],
    )
    def test_invalid_values_rejected(
        self, monkeypatch: pytest.MonkeyPatch, key: str, value: str
    ) -> None:
        """Bad configuration must fail at startup, not at the first request."""
        monkeypatch.setenv(key, value)
        with pytest.raises(ValidationError):
            Settings()

    def test_settings_are_frozen(self, settings: Settings) -> None:
        """Settings are immutable so nothing can mutate config at runtime."""
        with pytest.raises(ValidationError):
            settings.render_dpi = 300


class TestCaching:
    def test_get_settings_is_cached(self) -> None:
        assert get_settings() is get_settings()

    def test_reset_clears_cache(self) -> None:
        first = get_settings()
        reset_settings_cache()
        assert get_settings() is not first
