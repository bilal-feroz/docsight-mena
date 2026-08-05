"""Renders ``latest.md`` from an already-built :class:`EvaluationReport`.

Every number below is read from the report object passed in — never
recomputed, never hand-typed. If a number is wrong, it is wrong in
``latest.json`` too, because both come from the same source.
"""

from __future__ import annotations

from typing import Any

from evaluation.report import EvaluationReport, LanguageSectionModel

_LANGUAGE_LABELS = {"en": "English", "ar": "Arabic", "mixed": "Mixed"}


def _pct(value: float | None, *, digits: int = 1) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.{digits}f}%"


def _num(value: float | None, *, digits: int = 3) -> str:
    if value is None:
        return "n/a"
    return f"{value:.{digits}f}"


def _ms(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:,.0f} ms"


def _error_rate_row(label: str, data: dict[str, Any]) -> str:
    if data["status"] == "not_applicable":
        return (
            f"| {label} | not applicable "
            f"({data['n_documents_scored']}/{data['n_documents']} docs had reference text) |"
        )
    return (
        f"| {label} | {_pct(data['error_rate'])} "
        f"({data['total_errors']} errors / {data['total_reference_length']} chars, "
        f"{data['n_documents_scored']}/{data['n_documents']} docs) |"
    )


def _ocr_section(section: LanguageSectionModel) -> str:
    ocr = section.ocr
    return "\n".join(
        [
            "| Metric | Value |",
            "|---|---|",
            _error_rate_row("Character error rate (CER)", ocr["character_error_rate"]),
            _error_rate_row("Word error rate (WER)", ocr["word_error_rate"]),
            _error_rate_row("Digit error rate", ocr["digit_error_rate"]),
        ]
    )


def _fields_section(fields: dict[str, Any]) -> str:
    confusion = fields["confusion"]
    return "\n".join(
        [
            "| Metric | Value |",
            "|---|---|",
            f"| Field-level exact match (micro, pooled over all field instances) "
            f"| {_pct(fields['micro_exact_match_rate'])} |",
            f"| Normalized field exact match (micro) "
            f"| {_pct(fields['micro_normalized_exact_match_rate'])} |",
            f"| Field-level exact match (macro, mean over fields) "
            f"| {_pct(fields['macro_exact_match_rate'])} |",
            f"| Normalized field exact match (macro) "
            f"| {_pct(fields['macro_normalized_exact_match_rate'])} |",
            f"| Precision | {_pct(confusion['precision'])} |",
            f"| Recall | {_pct(confusion['recall'])} |",
            f"| F1 | {_pct(confusion['f1'])} |",
        ]
    )


def _per_field_table(fields: dict[str, Any]) -> str:
    per_field = fields["per_field"]
    lines = [
        "| Field | Docs | Exact match | Normalized match (accuracy) | Precision | Recall | F1 |",
        "|---|---|---|---|---|---|---|",
    ]
    for name in sorted(per_field):
        agg = per_field[name]
        confusion = agg["confusion"]
        lines.append(
            f"| `{name}` | {agg['n_documents']} | {_pct(agg['exact_match_rate'])} | "
            f"{_pct(agg['normalized_exact_match_rate'])} | {_pct(confusion['precision'])} | "
            f"{_pct(confusion['recall'])} | {_pct(confusion['f1'])} |"
        )
    return "\n".join(lines)


def _line_items_section(li: dict[str, Any]) -> str:
    lines = [
        "| Metric | Value |",
        "|---|---|",
        f"| Row-count match rate | {_pct(li['row_count_match_rate'])} "
        f"({li['documents_with_row_count_match']}/{li['n_documents']} docs) |",
        f"| Spurious rows (extra, unmatched) | {li['total_spurious_rows']} |",
        f"| Cell accuracy (pooled) | {_pct(li['cell_accuracy'])} |",
    ]
    for column in sorted(li["cell_accuracy_by_column"]):
        lines.append(
            f"| Cell accuracy — `{column}` | {_pct(li['cell_accuracy_by_column'][column])} |"
        )
    return "\n".join(lines)


def _arithmetic_section(a: dict[str, Any]) -> str:
    evaluable = a["consistent"] + a["inconsistent"]
    return (
        f"`subtotal + vat == total` held on {a['consistent']}/{evaluable} "
        f"evaluable documents ({_pct(a['consistency_rate'])}); "
        f"{a['unknown']} document(s) had a missing amount and could not be evaluated."
    )


def _latency_section(latency: dict[str, Any]) -> str:
    lines = ["| Stage | N | p50 | p95 | mean | min | max |", "|---|---|---|---|---|---|---|"]
    for key, label in (("total_ms", "Total"), ("ocr_ms", "OCR"), ("extract_ms", "Extraction")):
        stats = latency[key]
        if stats is None:
            lines.append(f"| {label} | 0 | n/a | n/a | n/a | n/a | n/a |")
            continue
        lines.append(
            f"| {label} | {stats['n']} | {_ms(stats['p50_ms'])} | {_ms(stats['p95_ms'])} | "
            f"{_ms(stats['mean_ms'])} | {_ms(stats['min_ms'])} | {_ms(stats['max_ms'])} |"
        )
    return "\n".join(lines)


def _confidence_section(
    confidence: dict[str, Any], review: dict[str, Any], calibration: dict[str, Any]
) -> str:
    parts = [
        "**Confidence vs. correctness** (fields the system actually attempted):",
        "",
        f"- Mean confidence when correct: {_num(confidence['mean_confidence_correct'])} "
        f"(n={confidence['n_correct']})",
        f"- Mean confidence when incorrect: {_num(confidence['mean_confidence_incorrect'])} "
        f"(n={confidence['n_incorrect']})",
        f"- Gap (correct minus incorrect): {_num(confidence['gap'])} "
        "— positive and large is the healthy direction; near zero means confidence "
        "carries little information about correctness.",
        "",
        "**Review flag quality** — recall is ranked above precision: a wrong field that "
        "is not flagged is the worst outcome for a reviewer.",
        "",
        f"- Review recall (of wrong fields, fraction flagged): {_pct(review['recall'])}",
        "- Review precision (of flagged fields, fraction actually wrong): "
        f"{_pct(review['precision'])}",
        "",
    ]

    if calibration["sufficient_sample"]:
        parts.append(
            f"**Expected calibration error (ECE): "
            f"{_num(calibration['expected_calibration_error'])}** "
            f"(n={calibration['n_scored']}, >= {calibration['min_samples_required']} required)."
        )
    else:
        parts.append(
            "**Calibration: not headlined.** "
            f"Only {calibration['n_scored']} scored field instances were available "
            f"(>= {calibration['min_samples_required']} required for a stable estimate). "
            f"The raw computed ECE was {_num(calibration['expected_calibration_error'])}, "
            "included for completeness only — do not treat it as a reliable calibration "
            "measurement at this sample size."
        )
    return "\n".join(parts)


def _oracle_row(label: str, oracle_value: float | None, real_value: float | None) -> str:
    gap = "n/a"
    if oracle_value is not None and real_value is not None:
        gap = f"{(oracle_value - real_value) * 100:+.1f} pts"
    return f"| {label} | {_pct(oracle_value)} | {_pct(real_value)} | {gap} |"


def _oracle_vs_real_table(section: LanguageSectionModel) -> str:
    real, oracle = section.fields, section.oracle_fields
    real_li, oracle_li = section.line_items, section.oracle_line_items
    real_ar, oracle_ar = section.arithmetic, section.oracle_arithmetic

    return "\n".join(
        [
            "| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |",
            "|---|---|---|---|",
            _oracle_row(
                "Field exact match (normalized, micro)",
                oracle["micro_normalized_exact_match_rate"],
                real["micro_normalized_exact_match_rate"],
            ),
            _oracle_row("Field F1", oracle["confusion"]["f1"], real["confusion"]["f1"]),
            _oracle_row(
                "Line-item cell accuracy", oracle_li["cell_accuracy"], real_li["cell_accuracy"]
            ),
            _oracle_row(
                "Arithmetic consistency rate",
                oracle_ar["consistency_rate"],
                real_ar["consistency_rate"],
            ),
        ]
    )


def _representative_failures(failures_payload: dict[str, Any], *, per_field_limit: int = 3) -> str:
    mismatches: list[dict[str, Any]] = failures_payload["field_mismatches"]
    if not mismatches:
        return "No field mismatches recorded."

    by_field: dict[str, list[dict[str, Any]]] = {}
    for record in mismatches:
        by_field.setdefault(str(record["field"]), []).append(record)

    lines = [
        "| Field | Document | Language | Expected | Predicted | Confidence | Flagged |",
        "|---|---|---|---|---|---|---|",
    ]
    for field_name in sorted(by_field):
        for record in by_field[field_name][:per_field_limit]:
            lines.append(
                f"| `{field_name}` | {record['doc_id']} | {record['language']} | "
                f"`{record['expected_normalized']}` | `{record['predicted_normalized']}` | "
                f"{record['confidence']:.2f} | "
                f"{'yes' if record['was_flagged_for_review'] else 'no'} |"
            )

    total = len(mismatches)
    shown = sum(min(len(v), per_field_limit) for v in by_field.values())
    lines.append("")
    lines.append(
        f"Showing {shown} of {total} recorded mismatches (up to {per_field_limit} per field). "
        "The complete list, including every line-item cell mismatch, is in `failures.json`."
    )
    return "\n".join(lines)


def _language_subsection(section: LanguageSectionModel) -> list[str]:
    return [
        f"{section.n_documents} documents.",
        "",
        "**OCR**",
        "",
        _ocr_section(section),
        "",
        "**Fields**",
        "",
        _fields_section(section.fields),
        "",
        "**Line items**",
        "",
        _line_items_section(section.line_items),
        "",
        "**Arithmetic:** " + _arithmetic_section(section.arithmetic),
        "",
        "**Oracle vs. real**",
        "",
        _oracle_vs_real_table(section),
        "",
    ]


def render_markdown(report: EvaluationReport, failures_payload: dict[str, Any]) -> str:
    env = report.environment
    corpus = report.corpus

    sections: list[str] = [
        "# DocSight MENA — Evaluation Report",
        "",
        "**This report measures the real pipeline (rendering, orientation "
        f"correction, {env.provider} OCR, normalization, rule-based field "
        "extraction) against a synthetic, held-out-font corpus. It is not a "
        "measurement of real-world accuracy.** See Limitations.",
        "",
        f"- Run ID: `{report.run_id}`",
        f"- Generated: {report.generated_at_utc}",
        f"- Git commit: `{report.git_commit or 'unknown'}`",
        f"- Wall time: {report.wall_time_seconds:.1f} s "
        f"for {report.n_attempted} attempted documents",
        "",
        "## Environment",
        "",
        "| | |",
        "|---|---|",
        f"| OCR provider | `{env.provider}` |",
        f"| Device | `{env.device}` |",
        f"| CUDA available | {env.cuda_available} |",
        f"| Python | {env.python_version} |",
        f"| Platform | {env.platform} |",
        f"| docsight version | {env.docsight_version} |",
        f"| Pipeline version | {env.pipeline_version} |",
        "",
        "## Corpus composition",
        "",
        f"- Corpus version: `{corpus.version}`",
        f"- {corpus.docs_per_language} documents per language "
        f"({corpus.total_documents} total): English, Arabic, mixed Arabic-English",
        f"- Held-out fonts: {corpus.held_out_fonts} — {', '.join(corpus.font_names)}",
        f"- Seeds: `en` {corpus.seeds_by_language.get('en', [])}, "
        f"`ar` {corpus.seeds_by_language.get('ar', [])}, "
        f"`mixed` {corpus.seeds_by_language.get('mixed', [])}",
        "",
        "## Methodology",
        "",
        "Every document is run through the real production pipeline "
        "(`docsight.pipeline.run_pipeline`) **twice**: once with the `oracle` "
        "provider, which replays the generator's own ground-truth tokens "
        "(used as the reference OCR transcript and as an extraction-quality "
        "baseline with recognition held perfect), and once with the real "
        f"provider under test (`{env.provider}`). A document where either run "
        "raises an exception is excluded from every metric and recorded in "
        "`document_failures` — never partially scored, never silently dropped.",
        "",
        "OCR text metrics compare the real transcript against the oracle-"
        "assembled reference; both are built by the identical reading-order "
        "logic (`docsight.text.reading_order.assemble_lines`), so a WER "
        "difference reflects real OCR behaviour, not two different ordering "
        "algorithms. Extraction metrics compare the real pipeline's extracted "
        "invoice against the generator's ground truth.",
        "",
        f"Processed: {report.n_succeeded} succeeded, {report.n_failed} failed, "
        f"{report.n_attempted} attempted.",
        "",
        "## Results — overall",
        "",
        "### OCR quality",
        "",
        _ocr_section(report.overall),
        "",
        "### Field extraction",
        "",
        _fields_section(report.overall.fields),
        "",
        "### Line items",
        "",
        _line_items_section(report.overall.line_items),
        "",
        "### Arithmetic consistency",
        "",
        _arithmetic_section(report.overall.arithmetic),
        "",
        "### Performance",
        "",
        _latency_section(report.overall.latency),
        "",
        "### Confidence and calibration",
        "",
        _confidence_section(
            report.overall.confidence, report.overall.review, report.overall.calibration
        ),
        "",
        "## Oracle OCR vs. real OCR — overall",
        "",
        "Isolates extraction-rule quality from recognition quality: the left "
        "column runs the same extraction code on perfect (ground-truth) OCR "
        "input, so any gap between the columns is attributable to OCR, not to "
        "the rules.",
        "",
        _oracle_vs_real_table(report.overall),
        "",
    ]

    for language in ("en", "ar", "mixed"):
        section = report.by_language.get(language)
        sections.append(f"## Results — {_LANGUAGE_LABELS[language]}")
        sections.append("")
        if section is None:
            sections.append(
                "No documents in this language completed both pipeline runs; "
                "see `document_failures` in `failures.json`."
            )
            sections.append("")
            continue
        sections += _language_subsection(section)

    sections += [
        "## Results by field (overall)",
        "",
        _per_field_table(report.overall.fields),
        "",
        "## Representative failures",
        "",
        _representative_failures(failures_payload),
        "",
        "## Limitations",
        "",
        *[f"- {caveat}" for caveat in report.caveats],
        "",
    ]
    sections.append(
        f"- {report.n_failed} of {report.n_attempted} attempted documents failed "
        "entirely and are excluded from every metric above."
        if report.n_failed
        else "- No documents failed entirely; all attempted documents contributed "
        "to every metric above."
    )
    sections += [
        "",
        "## Reproduce this evaluation",
        "",
        "```bash",
        report.reproduce_command,
        "```",
        "",
    ]

    return "\n".join(sections)
