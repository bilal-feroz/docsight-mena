"""Assembles and writes the evaluation report.

Two guardrails against fabrication, both structural rather than a matter of
discipline:

1. Every number in ``latest.md`` is generated *from* the same in-memory report
   object serialised to ``latest.json`` — there is no second, hand-typed set of
   numbers for the Markdown. Grep this file for a bare numeric literal in the
   Markdown templates and you will not find one outside of formatting widths.
2. The top-level structure is validated by :class:`EvaluationReport`, a Pydantic
   model. A report builder that forgets to fill in a required section fails
   loudly at construction time rather than silently shipping a report with a
   missing section.
"""

from __future__ import annotations

import json
import platform
import subprocess
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from ulid import ULID

from docsight import __version__ as docsight_version
from docsight.pipeline import PIPELINE_VERSION
from evaluation.aggregate import AggregatedRun, LanguageReport, aggregate_run
from evaluation.corpus import CorpusManifest
from evaluation.metrics import MIN_SAMPLES_FOR_CALIBRATION
from evaluation.runner import DocumentEvalResult, TimedRun

SCHEMA_VERSION = "1.0"

REPRODUCE_COMMAND = "python -m evaluation.run --provider easyocr --device cuda"

# Stated once, referenced everywhere a number might be misread as more general
# than it is. Every one of these is a real, load-bearing caveat, not boilerplate
# - each corresponds to a specific decision documented in docs/data-strategy.md,
# docs/evaluation-plan.md or an ADR.
STANDARD_CAVEATS: tuple[str, ...] = (
    "Metrics published from corpus version eval-corpus-v1 are INVALID for "
    "Arabic and mixed-language documents and must not be compared against "
    "these. v1 rendered Arabic as Presentation Forms, which the evaluation "
    "font does not encode, so its Arabic pages contained only .notdef boxes "
    "and both providers read those boxes correctly "
    "(reports/evaluation/rendering-corpus-migration.md). v1 English numbers "
    "are also not directly comparable: 0 of 36 v1 pages are byte-identical to "
    "v2, verified by hashing both corpora.",
    "Correct rendering makes the Arabic numbers meaningful, not general. No "
    "real-world Arabic invoice performance has been measured and none can be "
    "inferred from these results.",
    "Synthetic corpus only. These numbers measure the system against its own "
    "renderer and do not predict accuracy on real-world scanned invoices - no "
    "public Arabic invoice dataset with field-level ground truth exists "
    "(docs/data-strategy.md).",
    "The evaluation typeface (Scheherazade New) is held out from the three "
    "development fonts, but it is a single font, not a representative sample "
    "of typefaces - 'held out' here means 'not used during development,' not "
    "broad font coverage.",
    "Documents are undegraded: no rotation, blur, compression artefacts, or "
    "perspective distortion. Real scans are noisier than this corpus.",
    "A document where either the oracle or the real pipeline run raised an "
    "exception is excluded entirely from every metric, not partially scored. "
    "See document_failures for the full list; their exclusion changes "
    "denominators and is not hidden by padding them back in.",
)


def _git_commit() -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            cwd=Path(__file__).resolve().parents[2],
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


# --------------------------------------------------------------------------
# JSON-safe conversion of the internal (dataclass) aggregate objects.
# --------------------------------------------------------------------------


def _error_rate_dict(pooled: Any) -> dict[str, Any]:
    return {
        "error_rate": pooled.error_rate,
        "status": "measured" if pooled.error_rate is not None else "not_applicable",
        "n_documents": pooled.n_documents,
        "n_documents_scored": pooled.n_documents_scored,
        "total_reference_length": pooled.total_reference_length,
        "total_errors": pooled.total_errors,
    }


def _confusion_dict(confusion: Any) -> dict[str, Any]:
    return {
        "true_positive": confusion.true_positive,
        "false_positive": confusion.false_positive,
        "false_negative": confusion.false_negative,
        "true_negative": confusion.true_negative,
        "precision": confusion.precision,
        "recall": confusion.recall,
        "f1": confusion.f1,
    }


def _field_aggregate_dict(field_aggregate: Any) -> dict[str, Any]:
    return {
        "field_name": field_aggregate.field_name,
        "n_documents": field_aggregate.n_documents,
        "exact_match_rate": field_aggregate.exact_match_rate,
        "normalized_exact_match_rate": field_aggregate.normalized_exact_match_rate,
        "confusion": _confusion_dict(field_aggregate.confusion),
    }


def _fields_summary_dict(overall: Any) -> dict[str, Any]:
    return {
        "micro_exact_match_rate": overall.micro_exact_match_rate,
        "micro_normalized_exact_match_rate": overall.micro_normalized_exact_match_rate,
        "macro_exact_match_rate": overall.macro_exact_match_rate,
        "macro_normalized_exact_match_rate": overall.macro_normalized_exact_match_rate,
        "confusion": _confusion_dict(overall.confusion),
        "per_field": {
            name: _field_aggregate_dict(agg) for name, agg in sorted(overall.per_field.items())
        },
    }


def _line_items_dict(aggregate: Any) -> dict[str, Any]:
    return {
        "n_documents": aggregate.n_documents,
        "documents_with_row_count_match": aggregate.documents_with_row_count_match,
        "row_count_match_rate": aggregate.row_count_match_rate,
        "total_spurious_rows": aggregate.total_spurious_rows,
        "cell_accuracy": aggregate.cell_accuracy,
        "cell_accuracy_by_column": aggregate.cell_accuracy_by_column,
        "confusion": _confusion_dict(aggregate.confusion),
    }


def _arithmetic_dict(aggregate: Any) -> dict[str, Any]:
    return {
        "n_documents": aggregate.n_documents,
        "consistent": aggregate.consistent,
        "inconsistent": aggregate.inconsistent,
        "unknown": aggregate.unknown,
        "consistency_rate": aggregate.consistency_rate,
    }


def _latency_dict(stats: Any) -> dict[str, Any] | None:
    if stats is None:
        return None
    return {
        "n": stats.n,
        "mean_ms": stats.mean_ms,
        "p50_ms": stats.p50_ms,
        "p95_ms": stats.p95_ms,
        "min_ms": stats.min_ms,
        "max_ms": stats.max_ms,
    }


def _confidence_dict(summary: Any) -> dict[str, Any]:
    return {
        "n_scored": summary.n_scored,
        "n_correct": summary.n_correct,
        "n_incorrect": summary.n_incorrect,
        "mean_confidence_correct": summary.mean_confidence_correct,
        "mean_confidence_incorrect": summary.mean_confidence_incorrect,
        "gap": summary.gap,
    }


def _calibration_dict(result: Any) -> dict[str, Any]:
    return {
        "n_scored": result.n_scored,
        "expected_calibration_error": result.expected_calibration_error,
        "sufficient_sample": result.sufficient_sample,
        "min_samples_required": MIN_SAMPLES_FOR_CALIBRATION,
        "bins": [
            {
                "lower": b.lower,
                "upper": b.upper,
                "n": b.n,
                "mean_confidence": b.mean_confidence,
                "accuracy": b.accuracy,
            }
            for b in result.bins
        ],
    }


def _review_dict(quality: Any) -> dict[str, Any]:
    return {
        "n_flagged": quality.n_flagged,
        "n_wrong": quality.n_wrong,
        "n_flagged_and_wrong": quality.n_flagged_and_wrong,
        "precision": quality.precision,
        "recall": quality.recall,
    }


def _language_section_dict(report: LanguageReport) -> dict[str, Any]:
    return {
        "scope": report.scope,
        "n_documents": report.n_documents,
        "ocr": {
            "character_error_rate": _error_rate_dict(report.ocr_cer),
            "word_error_rate": _error_rate_dict(report.ocr_wer),
            "digit_error_rate": _error_rate_dict(report.ocr_digit_error_rate),
        },
        "fields": _fields_summary_dict(report.fields),
        "oracle_fields": _fields_summary_dict(report.oracle_fields),
        "line_items": _line_items_dict(report.line_items),
        "oracle_line_items": _line_items_dict(report.oracle_line_items),
        "arithmetic": _arithmetic_dict(report.arithmetic),
        "oracle_arithmetic": _arithmetic_dict(report.oracle_arithmetic),
        "latency": {
            "total_ms": _latency_dict(report.latency_total_ms),
            "ocr_ms": _latency_dict(report.latency_ocr_ms),
            "extract_ms": _latency_dict(report.latency_extract_ms),
        },
        "confidence": _confidence_dict(report.confidence),
        "calibration": _calibration_dict(report.calibration),
        "review": _review_dict(report.review),
    }


# --------------------------------------------------------------------------
# Top-level schema. Loosely typed on deeply-nested internals (already built by
# tested pure functions above); strictly required at the section level, which
# is where a report-builder bug ("forgot to fill in arithmetic") would show up.
# --------------------------------------------------------------------------


class LanguageSectionModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: str
    n_documents: int
    ocr: dict[str, Any]
    fields: dict[str, Any]
    oracle_fields: dict[str, Any]
    line_items: dict[str, Any]
    oracle_line_items: dict[str, Any]
    arithmetic: dict[str, Any]
    oracle_arithmetic: dict[str, Any]
    latency: dict[str, Any]
    confidence: dict[str, Any]
    calibration: dict[str, Any]
    review: dict[str, Any]


class EnvironmentModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str
    device: str
    cuda_available: bool
    python_version: str
    platform: str
    docsight_version: str
    pipeline_version: str


class CorpusModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str
    docs_per_language: int
    total_documents: int
    seeds_by_language: dict[str, list[int]]
    held_out_fonts: bool
    font_names: list[str]
    font_sha256: dict[str, str]
    renderer: str


class DocumentFailureModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_id: str
    language: str
    seed: int
    stage: str
    error_type: str
    error_message: str


class EvaluationReport(BaseModel):
    """The full, schema-validated evaluation report.

    Constructing this with a required field missing raises immediately -
    that is the entire point of using a Pydantic model here rather than a
    bare dict.
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    run_id: str
    generated_at_utc: str
    git_commit: str | None

    environment: EnvironmentModel
    corpus: CorpusModel

    wall_time_seconds: float
    n_attempted: int
    n_succeeded: int
    n_failed: int

    overall: LanguageSectionModel
    by_language: dict[str, LanguageSectionModel]

    document_failures: list[DocumentFailureModel]

    caveats: list[str]
    reproduce_command: str


def build_report(
    timed_run: TimedRun, manifest: CorpusManifest, *, provider_override_command: str | None = None
) -> EvaluationReport:
    """Assemble the full report from a completed evaluation run.

    Raises if there are zero successfully-scored documents - a report with no
    data would only mislead, and the caller (the CLI) is expected to surface
    that as a hard failure rather than write an empty report file.
    """
    run = timed_run.results
    aggregated: AggregatedRun | None = aggregate_run(run.results)
    if aggregated is None:
        raise RuntimeError(
            f"every document failed ({len(run.failures)} failures); "
            "there is nothing to report. See the failure list for causes."
        )

    return EvaluationReport(
        run_id=str(ULID()),
        generated_at_utc=datetime.now(UTC).isoformat(),
        git_commit=_git_commit(),
        environment=EnvironmentModel(
            provider=run.provider_name,
            device=run.device,
            cuda_available=run.cuda_available,
            python_version=sys.version.split()[0],
            platform=platform.platform(),
            docsight_version=docsight_version,
            pipeline_version=PIPELINE_VERSION,
        ),
        corpus=CorpusModel(
            version=manifest.version,
            docs_per_language=manifest.docs_per_language,
            total_documents=manifest.total_documents,
            seeds_by_language=manifest.seeds_by_language,
            held_out_fonts=manifest.held_out_fonts,
            font_names=manifest.font_names,
            font_sha256=manifest.font_sha256,
            renderer=manifest.renderer,
        ),
        wall_time_seconds=timed_run.wall_time_seconds,
        n_attempted=run.n_attempted,
        n_succeeded=len(run.results),
        n_failed=len(run.failures),
        overall=LanguageSectionModel.model_validate(_language_section_dict(aggregated.overall)),
        by_language={
            language: LanguageSectionModel.model_validate(_language_section_dict(section))
            for language, section in aggregated.by_language.items()
        },
        document_failures=[
            DocumentFailureModel(
                doc_id=failure.doc_id,
                language=failure.language,
                seed=failure.seed,
                stage=failure.stage,
                error_type=failure.error_type,
                error_message=failure.error_message,
            )
            for failure in run.failures
        ],
        caveats=list(STANDARD_CAVEATS),
        reproduce_command=provider_override_command or REPRODUCE_COMMAND,
    )


# --------------------------------------------------------------------------
# failures.json — every field mismatch and every document failure, compact.
# --------------------------------------------------------------------------


def build_failures_payload(
    run_results: list[DocumentEvalResult], document_failures: list[Any]
) -> dict[str, Any]:
    """Every failing field and every failed document, preserved in full.

    Compact records only (field names, values, confidence) - no OCR token
    dumps, no images. Nothing here is sampled or truncated: "preserve failed
    examples instead of hiding them" means every one of them, not the first few.
    """
    field_mismatches: list[dict[str, Any]] = []
    for result in run_results:
        for outcome in result.field_outcomes:
            if outcome.normalized_match:
                continue
            field_mismatches.append(
                {
                    "kind": "field_mismatch",
                    "doc_id": outcome.document_id,
                    "language": outcome.language,
                    "field": outcome.field_name,
                    "expected_value": outcome.truth_value,
                    "expected_normalized": outcome.truth_normalized,
                    "predicted_value": outcome.predicted_value,
                    "predicted_normalized": outcome.predicted_normalized,
                    "confidence": outcome.confidence,
                    "was_flagged_for_review": outcome.needs_review,
                }
            )
        for outcome in result.line_items.cell_outcomes:
            if outcome.normalized_match:
                continue
            field_mismatches.append(
                {
                    "kind": "line_item_cell_mismatch",
                    "doc_id": outcome.document_id,
                    "language": outcome.language,
                    "field": outcome.field_name,
                    "expected_value": outcome.truth_value,
                    "expected_normalized": outcome.truth_normalized,
                    "predicted_value": outcome.predicted_value,
                    "predicted_normalized": outcome.predicted_normalized,
                    "confidence": outcome.confidence,
                    "was_flagged_for_review": outcome.needs_review,
                }
            )

    return {
        "schema_version": SCHEMA_VERSION,
        "n_document_failures": len(document_failures),
        "n_field_mismatches": len(field_mismatches),
        "document_failures": [asdict(f) for f in document_failures],
        "field_mismatches": field_mismatches,
    }


def write_report_files(
    report: EvaluationReport,
    failures_payload: dict[str, Any],
    markdown: str,
    out_dir: Path,
) -> None:
    """Write latest.json, latest.md and failures.json.

    README.md in the same directory is static and hand-maintained; this
    function never touches it, so a report run cannot accidentally overwrite
    its own explanation of what the directory contains.
    """
    out_dir.mkdir(parents=True, exist_ok=True)

    (out_dir / "latest.json").write_text(
        json.dumps(report.model_dump(mode="json"), indent=2, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )
    (out_dir / "failures.json").write_text(
        json.dumps(failures_payload, indent=2, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )
    (out_dir / "latest.md").write_text(markdown, encoding="utf-8")
