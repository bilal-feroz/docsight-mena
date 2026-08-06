"""API tests, including the complete upload -> JSON path.

The worker runs a separate process in production. Here it is driven inline
between requests, which is what lets the asynchronous contract be asserted
honestly: the API must return ``202`` with no result, and the result must appear
only after the worker has done the work.
"""

from __future__ import annotations

import io
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from docsight.api import API_PREFIX, create_app
from docsight.api.context import REQUEST_ID_HEADER
from docsight.config import Settings
from docsight.db import create_all, create_db_engine, create_session_factory
from docsight.ingest import DocumentStorage
from docsight.ocr import OracleOcrProvider
from docsight.schemas.enums import DocumentStatus, Language, ReviewStatus
from docsight.worker import Worker
from synthetic.fonts import DEV_FONTS, FontsMissingError, require_fonts
from synthetic.generate import GeneratedDocument, generate_document

ALL_LANGUAGES = [Language.EN, Language.AR, Language.MIXED]


@pytest.fixture(scope="session", autouse=True)
def _require_fonts() -> None:
    try:
        require_fonts(DEV_FONTS)
    except FontsMissingError as exc:
        pytest.skip(str(exc))


class Harness:
    """An API client plus a worker sharing one database and storage root."""

    def __init__(self, client: TestClient, settings: Settings, tmp_path: Path) -> None:
        self.client = client
        self.settings = settings
        self.ground_truth_dir = settings.oracle_ground_truth_dir
        self.storage = DocumentStorage(settings.storage_root_resolved)
        engine = create_db_engine(settings.database_url)
        create_all(engine)
        self.session_factory: sessionmaker[Session] = create_session_factory(engine)

    def upload(self, document: GeneratedDocument, filename: str = "invoice.png") -> str:
        buffer = io.BytesIO()
        document.image.save(buffer, format="PNG")
        response = self.client.post(
            f"{API_PREFIX}/documents",
            files={"file": (filename, buffer.getvalue(), "image/png")},
        )
        assert response.status_code == 202, response.text
        document_id: str = response.json()["document_id"]

        # The oracle provider resolves ground truth by the document's id, so the
        # generator's payload is filed under the id the API just issued.
        self.ground_truth_dir.mkdir(parents=True, exist_ok=True)
        (self.ground_truth_dir / f"{document_id}.json").write_text(
            json.dumps(document.ground_truth_payload(), ensure_ascii=False), encoding="utf-8"
        )
        return document_id

    def process_pending(self) -> None:
        provider = OracleOcrProvider(self.ground_truth_dir)
        worker = Worker(
            settings=self.settings,
            session_factory=self.session_factory,
            provider=provider,
            storage=self.storage,
        )
        while worker.run_once():
            pass


@pytest.fixture
def harness(tmp_path: Path) -> Iterator[Harness]:
    settings = Settings(
        database_url=f"sqlite+pysqlite:///{tmp_path / 'api.sqlite3'}",
        storage_root=tmp_path / "storage",
        oracle_ground_truth_dir=tmp_path / "ground-truth",
        ocr_provider="oracle",
        log_json=True,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield Harness(client, settings, tmp_path)


class TestHealth:
    def test_liveness_is_dependency_free(self, harness: Harness) -> None:
        """A liveness probe that touches the database restarts a healthy API
        when the database blips."""
        response = harness.client.get(f"{API_PREFIX}/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

    def test_readiness_checks_dependencies(self, harness: Harness) -> None:
        response = harness.client.get(f"{API_PREFIX}/ready")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ready"
        assert body["database"] is True
        assert body["ocr_provider_ready"] is True

    def test_readiness_exposes_no_version_detail(self, harness: Harness) -> None:
        body = harness.client.get(f"{API_PREFIX}/ready").json()
        assert set(body) == {"status", "database", "ocr_provider_ready"}


class TestRequestContext:
    def test_every_response_carries_a_request_id(self, harness: Harness) -> None:
        response = harness.client.get(f"{API_PREFIX}/health")
        assert response.headers[REQUEST_ID_HEADER]

    def test_inbound_request_id_is_propagated(self, harness: Harness) -> None:
        response = harness.client.get(
            f"{API_PREFIX}/health", headers={REQUEST_ID_HEADER: "trace-abc"}
        )
        assert response.headers[REQUEST_ID_HEADER] == "trace-abc"

    def test_request_id_is_length_capped(self, harness: Harness) -> None:
        """It is echoed back and written to logs, so it cannot be unbounded."""
        response = harness.client.get(
            f"{API_PREFIX}/health", headers={REQUEST_ID_HEADER: "x" * 500}
        )
        assert len(response.headers[REQUEST_ID_HEADER]) == 64

    def test_errors_carry_the_request_id(self, harness: Harness) -> None:
        response = harness.client.get(f"{API_PREFIX}/documents/01JUNKNOWNUNKNOWNUNKNOWN99")
        assert response.status_code == 404
        assert response.json()["error"]["request_id"]


class TestUploadValidation:
    def test_rejects_a_disallowed_extension(self, harness: Harness) -> None:
        response = harness.client.post(
            f"{API_PREFIX}/documents",
            files={"file": ("evil.exe", b"MZ\x90\x00", "application/octet-stream")},
        )
        assert response.status_code == 415
        assert response.json()["error"]["code"] == "unsupported_media_type"

    def test_rejects_content_that_contradicts_the_extension(self, harness: Harness) -> None:
        response = harness.client.post(
            f"{API_PREFIX}/documents",
            files={"file": ("x.png", b"%PDF-1.7 pretending", "image/png")},
        )
        assert response.status_code == 415
        assert response.json()["error"]["code"] == "content_mismatch"

    def test_rejects_an_oversize_upload(self, tmp_path: Path) -> None:
        settings = Settings(
            database_url=f"sqlite+pysqlite:///{tmp_path / 'small.sqlite3'}",
            storage_root=tmp_path / "storage",
            max_upload_bytes=512,
        )
        with TestClient(create_app(settings)) as client:
            payload = io.BytesIO()
            generate_document(42, language=Language.EN).image.save(payload, format="PNG")
            response = client.post(
                f"{API_PREFIX}/documents",
                files={"file": ("big.png", payload.getvalue(), "image/png")},
            )
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "file_too_large"

    def test_error_bodies_leak_nothing(self, harness: Harness) -> None:
        response = harness.client.post(
            f"{API_PREFIX}/documents",
            files={"file": ("../../etc/passwd.exe", b"x", "application/octet-stream")},
        )
        body = response.text
        assert "passwd" not in body
        assert "Traceback" not in body
        assert "docsight" not in body

    def test_unknown_document_is_404(self, harness: Harness) -> None:
        response = harness.client.get(f"{API_PREFIX}/documents/01ABCDEFGHJKMNPQRSTVWXYZ00")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"

    def test_traversal_in_the_path_is_rejected(self, harness: Harness) -> None:
        response = harness.client.get(f"{API_PREFIX}/documents/..%2F..%2Fsecrets/export")
        assert response.status_code in {400, 404}
        assert "secrets" not in response.text


class TestAsynchronousContract:
    def test_upload_returns_202_with_no_result(self, harness: Harness) -> None:
        """Extraction cannot be synchronous: OCR costs seconds to tens of
        seconds per page (ADR-0004)."""
        document = generate_document(42, language=Language.EN)
        document_id = harness.upload(document)

        response = harness.client.get(f"{API_PREFIX}/documents/{document_id}")
        body = response.json()
        assert body["status"] == DocumentStatus.PENDING
        assert body["result"] is None

    def test_result_appears_only_after_the_worker_runs(self, harness: Harness) -> None:
        document = generate_document(42, language=Language.EN)
        document_id = harness.upload(document)

        assert harness.client.get(f"{API_PREFIX}/documents/{document_id}").json()["result"] is None
        harness.process_pending()

        body = harness.client.get(f"{API_PREFIX}/documents/{document_id}").json()
        assert body["status"] == DocumentStatus.COMPLETED
        assert body["result"] is not None


class TestEndToEnd:
    """upload -> job -> OCR -> extraction -> schema-valid JSON with evidence."""

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_complete_path(self, harness: Harness, language: Language) -> None:
        source = generate_document(42, language=language)
        document_id = harness.upload(source)
        harness.process_pending()

        body = harness.client.get(f"{API_PREFIX}/documents/{document_id}").json()
        assert body["status"] == DocumentStatus.COMPLETED, body.get("error")

        result = body["result"]
        truth = source.ground_truth

        # Field values match ground truth.
        assert result["invoice_number"]["normalized_value"] == (
            truth.invoice_number.normalized_value
        )
        assert result["total_amount"]["normalized_value"] == str(
            truth.total_amount.normalized_value
        )
        assert result["language"] == language.value

        # Every present field carries bounding-box evidence inside the page.
        for name, field in result.items():
            if not isinstance(field, dict) or "bbox" not in field:
                continue
            if field.get("value") is None:
                continue
            bbox = field["bbox"]
            assert bbox is not None, f"{name} has a value but no bounding box"
            assert 0 <= bbox["x0"] < bbox["x1"] <= bbox["page_width"]
            assert 0 <= bbox["y0"] < bbox["y1"] <= bbox["page_height"]

        assert result["line_items"], "no line items extracted"
        assert body["timings_ms"]["total"] >= 0

    @pytest.mark.parametrize("language", ALL_LANGUAGES)
    def test_response_is_schema_valid(self, harness: Harness, language: Language) -> None:
        """The response must re-validate as the domain model, not merely be
        JSON-shaped."""
        from docsight.schemas.invoice import InvoiceDocument

        document_id = harness.upload(generate_document(43, language=language))
        harness.process_pending()

        result = harness.client.get(f"{API_PREFIX}/documents/{document_id}").json()["result"]
        invoice = InvoiceDocument.model_validate(result)
        assert invoice.arithmetic_is_consistent is True

    def test_result_carries_effective_value_before_export(self, harness: Harness) -> None:
        """A reviewer must see the effective value while reviewing, not only
        after export — the precedence rule must not be reimplemented client-side."""
        document_id = harness.upload(generate_document(42, language=Language.EN))
        harness.process_pending()

        result = harness.client.get(f"{API_PREFIX}/documents/{document_id}").json()["result"]
        field = result["vendor_name"]
        assert field["effective_value"] == field["value"]
        assert "has_evidence" in field

    def test_corrected_page_image_is_served(self, harness: Harness) -> None:
        document_id = harness.upload(generate_document(42, language=Language.AR))
        harness.process_pending()

        response = harness.client.get(f"{API_PREFIX}/documents/{document_id}/pages/1/image")
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/png"
        assert response.content.startswith(b"\x89PNG")

    def test_page_image_404s_before_processing(self, harness: Harness) -> None:
        document_id = harness.upload(generate_document(42, language=Language.EN))
        response = harness.client.get(f"{API_PREFIX}/documents/{document_id}/pages/1/image")
        assert response.status_code == 404


class TestReview:
    def _completed(self, harness: Harness, language: Language = Language.EN) -> str:
        document_id = harness.upload(generate_document(42, language=language))
        harness.process_pending()
        return document_id

    def test_correction_is_stored_without_losing_the_prediction(self, harness: Harness) -> None:
        """The record must keep both what the system read and what a human said
        it should be."""
        document_id = self._completed(harness)
        before = harness.client.get(f"{API_PREFIX}/documents/{document_id}").json()["result"]
        original = before["vendor_name"]["value"]

        response = harness.client.patch(
            f"{API_PREFIX}/documents/{document_id}/fields",
            json={"corrections": [{"field_path": "vendor_name", "value": "Corrected Vendor"}]},
        )
        assert response.status_code == 200, response.text

        field = response.json()["result"]["vendor_name"]
        assert field["human_corrected_value"] == "Corrected Vendor"
        assert field["value"] == original
        assert field["is_corrected"] is True
        assert field["needs_review"] is False

    def test_correction_moves_the_document_into_review(self, harness: Harness) -> None:
        document_id = self._completed(harness)
        response = harness.client.patch(
            f"{API_PREFIX}/documents/{document_id}/fields",
            json={"corrections": [{"field_path": "customer_name", "value": "X"}]},
        )
        assert response.json()["review_status"] == ReviewStatus.IN_REVIEW

    def test_line_item_cell_can_be_corrected(self, harness: Harness) -> None:
        document_id = self._completed(harness)
        response = harness.client.patch(
            f"{API_PREFIX}/documents/{document_id}/fields",
            json={"corrections": [{"field_path": "line_items.0.unit_price", "value": "99.00"}]},
        )
        assert response.status_code == 200, response.text
        cell = response.json()["result"]["line_items"][0]["unit_price"]
        assert cell["human_corrected_value"] == "99.00"

    def test_unknown_field_fails_the_whole_request(self, harness: Harness) -> None:
        """A partially-applied correction set leaves the reviewer believing work
        was saved that was not."""
        document_id = self._completed(harness)
        response = harness.client.patch(
            f"{API_PREFIX}/documents/{document_id}/fields",
            json={
                "corrections": [
                    {"field_path": "vendor_name", "value": "Applied?"},
                    {"field_path": "not_a_field", "value": "X"},
                ]
            },
        )
        assert response.status_code == 422

        after = harness.client.get(f"{API_PREFIX}/documents/{document_id}").json()["result"]
        assert after["vendor_name"]["human_corrected_value"] is None

    def test_corrections_are_persisted_across_requests(self, harness: Harness) -> None:
        document_id = self._completed(harness)
        harness.client.patch(
            f"{API_PREFIX}/documents/{document_id}/fields",
            json={"corrections": [{"field_path": "vendor_name", "value": "Persisted"}]},
        )
        reloaded = harness.client.get(f"{API_PREFIX}/documents/{document_id}").json()
        assert reloaded["result"]["vendor_name"]["human_corrected_value"] == "Persisted"

    def test_review_status_can_be_set(self, harness: Harness) -> None:
        document_id = self._completed(harness)
        response = harness.client.post(
            f"{API_PREFIX}/documents/{document_id}/review",
            json={"review_status": "approved"},
        )
        assert response.status_code == 200
        assert response.json()["review_status"] == ReviewStatus.APPROVED

    def test_correcting_an_unprocessed_document_is_409(self, harness: Harness) -> None:
        document_id = harness.upload(generate_document(42, language=Language.EN))
        response = harness.client.patch(
            f"{API_PREFIX}/documents/{document_id}/fields",
            json={"corrections": [{"field_path": "vendor_name", "value": "X"}]},
        )
        assert response.status_code == 409


class TestExport:
    def test_export_resolves_corrections(self, harness: Harness) -> None:
        """``effective_value`` means a consumer never reimplements the
        correction-precedence rule."""
        document_id = harness.upload(generate_document(42, language=Language.MIXED))
        harness.process_pending()
        harness.client.patch(
            f"{API_PREFIX}/documents/{document_id}/fields",
            json={"corrections": [{"field_path": "vendor_name", "value": "Reviewed Vendor"}]},
        )

        response = harness.client.get(f"{API_PREFIX}/documents/{document_id}/export")
        assert response.status_code == 200

        exported = response.json()["exported_fields"]
        assert exported["vendor_name"]["effective_value"] == "Reviewed Vendor"
        # Uncorrected fields fall back to the extracted value.
        assert exported["invoice_number"]["effective_value"] == exported["invoice_number"]["value"]

    def test_export_includes_evidence(self, harness: Harness) -> None:
        document_id = harness.upload(generate_document(42, language=Language.EN))
        harness.process_pending()
        exported = harness.client.get(f"{API_PREFIX}/documents/{document_id}/export").json()[
            "exported_fields"
        ]
        assert exported["invoice_number"]["bbox"] is not None

    def test_export_before_processing_is_409(self, harness: Harness) -> None:
        document_id = harness.upload(generate_document(42, language=Language.EN))
        response = harness.client.get(f"{API_PREFIX}/documents/{document_id}/export")
        assert response.status_code == 409


class TestListing:
    def test_recent_documents_are_listed(self, harness: Harness) -> None:
        for language in ALL_LANGUAGES:
            harness.upload(generate_document(42, language=language))
        response = harness.client.get(f"{API_PREFIX}/documents")
        assert response.status_code == 200
        assert len(response.json()) == 3
