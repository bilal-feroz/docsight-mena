"""Tests for structured logging and content redaction.

The redaction test is a privacy guarantee, not a formatting preference: OCR text
and extracted field values are document content and must never be persisted to
logs.
"""

from __future__ import annotations

import json
import logging

import pytest
import structlog

from docsight.logging import configure_logging, get_logger, redact_content


class TestRedaction:
    @pytest.mark.parametrize(
        "key",
        [
            "text",
            "ocr_text",
            "value",
            "normalized_value",
            "filename",
            "original_filename",
            "field_value",
            "content",
            "tokens",
        ],
    )
    def test_content_keys_are_redacted(self, key: str) -> None:
        result = redact_content(None, "info", {"event": "extracted", key: "AED 12,450.00"})
        assert result[key] == "<redacted>"

    def test_safe_keys_pass_through(self) -> None:
        event = {
            "event": "stage_complete",
            "document_id": "01JABCDEF",
            "stage": "ocr",
            "duration_ms": 27600,
            "confidence": 0.76,
        }
        assert redact_content(None, "info", dict(event)) == event

    def test_arabic_content_is_redacted_not_leaked(self) -> None:
        """Redaction must trigger on the key, independent of the value's script."""
        result = redact_content(None, "info", {"event": "e", "text": "فاتورة ضريبية"})
        assert result["text"] == "<redacted>"
        assert "فاتورة" not in json.dumps(result, ensure_ascii=False)


class TestConfiguration:
    def test_json_output_is_parseable(self, capsys: pytest.CaptureFixture[str]) -> None:
        configure_logging(level="INFO", json_output=True)
        get_logger("test").info("stage_complete", document_id="01JABC", duration_ms=42)

        payload = json.loads(capsys.readouterr().out.strip())
        assert payload["event"] == "stage_complete"
        assert payload["document_id"] == "01JABC"
        assert payload["duration_ms"] == 42
        assert payload["level"] == "info"
        assert "timestamp" in payload

    def test_redaction_applies_through_the_real_pipeline(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """End-to-end: a careless call site still cannot leak content."""
        configure_logging(level="INFO", json_output=True)
        get_logger("test").info("oops", ocr_text="المجموع الكلي 12450")

        out = capsys.readouterr().out
        assert "المجموع" not in out
        assert json.loads(out.strip())["ocr_text"] == "<redacted>"

    def test_level_filtering(self, capsys: pytest.CaptureFixture[str]) -> None:
        configure_logging(level="WARNING", json_output=True)
        log = get_logger("test")
        log.info("suppressed")
        log.warning("emitted")

        out = capsys.readouterr().out
        assert "suppressed" not in out
        assert "emitted" in out

    def test_configure_is_idempotent(self) -> None:
        """Both the API and the worker call this; calling twice must be safe."""
        configure_logging(level="INFO", json_output=True)
        configure_logging(level="INFO", json_output=True)
        assert structlog.is_configured()

    @pytest.fixture(autouse=True)
    def _restore_logging(self) -> None:
        """Leave global logging state clean for other tests."""
        structlog.reset_defaults()
        logging.getLogger().handlers.clear()
