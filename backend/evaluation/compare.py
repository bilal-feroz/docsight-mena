"""Compare two evaluation reports and render the difference as Markdown.

    python -m evaluation.compare --baseline reports/evaluation/baseline.json \
        --current reports/evaluation/latest.json

Reads only the schema-validated report JSON that :mod:`evaluation.report`
writes — never a Markdown file, never a number typed by hand. The same
fabrication guardrail the report generator follows applies here: if a metric is
absent from one side it is printed as ``n/a`` rather than defaulted, because a
missing measurement and a measurement of zero are different claims.

Comparing two runs is only meaningful when they measured the same thing, so the
corpus version, document count, held-out-font setting and provider are checked
and any difference is stated in the output rather than quietly averaged over.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from docsight.config import ensure_utf8_stdio

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DIR = REPO_ROOT / "reports" / "evaluation"

Report = dict[str, Any]

# (label, path within a scope block, formatter, higher_is_better)
#
# `higher_is_better` is what lets the delta column say "better"/"worse" instead
# of leaving the reader to remember that a rising CER is a regression.
_Getter = Callable[[dict[str, Any]], float | None]


def _path(*keys: str) -> _Getter:
    def get(scope: dict[str, Any]) -> float | None:
        node: Any = scope
        for key in keys:
            if not isinstance(node, dict) or key not in node:
                return None
            node = node[key]
        return float(node) if isinstance(node, int | float) else None

    return get


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _ms(value: float) -> str:
    return f"{value:,.0f} ms"


_SCOPE_METRICS: tuple[tuple[str, _Getter, Callable[[float], str], bool], ...] = (
    ("OCR character error rate", _path("ocr", "character_error_rate", "error_rate"), _pct, False),
    ("OCR word error rate", _path("ocr", "word_error_rate", "error_rate"), _pct, False),
    ("Digit error rate", _path("ocr", "digit_error_rate", "error_rate"), _pct, False),
    ("Field exact match (raw, micro)", _path("fields", "micro_exact_match_rate"), _pct, True),
    (
        "Field exact match (normalized, micro)",
        _path("fields", "micro_normalized_exact_match_rate"),
        _pct,
        True,
    ),
    (
        "Field exact match (normalized, macro)",
        _path("fields", "macro_normalized_exact_match_rate"),
        _pct,
        True,
    ),
    ("Field precision", _path("fields", "confusion", "precision"), _pct, True),
    ("Field recall", _path("fields", "confusion", "recall"), _pct, True),
    ("Field F1", _path("fields", "confusion", "f1"), _pct, True),
    ("Line-item cell accuracy", _path("line_items", "cell_accuracy"), _pct, True),
    ("Line-item row-count match rate", _path("line_items", "row_count_match_rate"), _pct, True),
    ("Arithmetic consistency rate", _path("arithmetic", "consistency_rate"), _pct, True),
    ("p50 total latency", _path("latency", "total_ms", "p50_ms"), _ms, False),
    ("p95 total latency", _path("latency", "total_ms", "p95_ms"), _ms, False),
    ("p50 OCR-stage latency", _path("latency", "ocr_ms", "p50_ms"), _ms, False),
    ("p95 OCR-stage latency", _path("latency", "ocr_ms", "p95_ms"), _ms, False),
    ("p50 extraction-stage latency", _path("latency", "extract_ms", "p50_ms"), _ms, False),
    ("p95 extraction-stage latency", _path("latency", "extract_ms", "p95_ms"), _ms, False),
    (
        "Oracle-OCR field exact match (normalized, micro)",
        _path("oracle_fields", "micro_normalized_exact_match_rate"),
        _pct,
        True,
    ),
    (
        "Oracle-OCR line-item cell accuracy",
        _path("oracle_line_items", "cell_accuracy"),
        _pct,
        True,
    ),
)

_LINE_ITEM_COLUMNS = ("description", "quantity", "unit_price", "tax", "total")


def _delta_cell(
    before: float | None,
    after: float | None,
    render: Callable[[float], str],
    higher_is_better: bool,
) -> str:
    """Render the change, or say plainly that there is nothing to compare."""
    if before is None or after is None:
        return "n/a"
    change = after - before
    if change == 0:
        return "no change"
    rendered = render(abs(change))
    direction = "+" if change > 0 else "-"
    improved = (change > 0) == higher_is_better
    return f"{direction}{rendered} ({'better' if improved else 'worse'})"


def _cell(value: float | None, render: Callable[[float], str]) -> str:
    return "n/a" if value is None else render(value)


def _scope_table(baseline: dict[str, Any], current: dict[str, Any]) -> list[str]:
    rows = ["| Metric | Baseline | Current | Change |", "|---|---|---|---|"]
    for label, getter, render, higher_is_better in _SCOPE_METRICS:
        before, after = getter(baseline), getter(current)
        rows.append(
            f"| {label} | {_cell(before, render)} | {_cell(after, render)} | "
            f"{_delta_cell(before, after, render, higher_is_better)} |"
        )
    return rows


def _per_field_table(baseline: dict[str, Any], current: dict[str, Any]) -> list[str]:
    before_fields = baseline.get("fields", {}).get("per_field", {})
    after_fields = current.get("fields", {}).get("per_field", {})
    names = sorted(set(before_fields) | set(after_fields))

    rows = [
        "| Field | Baseline normalized match | Current normalized match | Change | "
        "Baseline F1 | Current F1 | Change |",
        "|---|---|---|---|---|---|---|",
    ]
    for name in names:
        before = before_fields.get(name, {})
        after = after_fields.get(name, {})
        match_before = _path("normalized_exact_match_rate")(before)
        match_after = _path("normalized_exact_match_rate")(after)
        f1_before = _path("confusion", "f1")(before)
        f1_after = _path("confusion", "f1")(after)
        rows.append(
            f"| `{name}` | {_cell(match_before, _pct)} | {_cell(match_after, _pct)} | "
            f"{_delta_cell(match_before, match_after, _pct, True)} | "
            f"{_cell(f1_before, _pct)} | {_cell(f1_after, _pct)} | "
            f"{_delta_cell(f1_before, f1_after, _pct, True)} |"
        )
    return rows


def _line_item_table(baseline: dict[str, Any], current: dict[str, Any]) -> list[str]:
    before = baseline.get("line_items", {}).get("cell_accuracy_by_column", {})
    after = current.get("line_items", {}).get("cell_accuracy_by_column", {})
    rows = ["| Column | Baseline | Current | Change |", "|---|---|---|---|"]
    for column in _LINE_ITEM_COLUMNS:
        cell_before = _path(column)(before)
        cell_after = _path(column)(after)
        rows.append(
            f"| `{column}` | {_cell(cell_before, _pct)} | {_cell(cell_after, _pct)} | "
            f"{_delta_cell(cell_before, cell_after, _pct, True)} |"
        )
    return rows


def _comparability_notes(baseline: Report, current: Report) -> list[str]:
    """State every way the two runs differ in what they measured.

    A comparison across a changed corpus or a changed provider is not a
    comparison of the same thing, and saying so is more useful than refusing to
    print the table.
    """
    checks = (
        ("corpus version", ("corpus", "version")),
        ("documents", ("corpus", "total_documents")),
        ("held-out fonts", ("corpus", "held_out_fonts")),
        ("OCR provider", ("environment", "provider")),
        ("device", ("environment", "device")),
        ("docsight version", ("environment", "docsight_version")),
        ("pipeline version", ("environment", "pipeline_version")),
    )
    notes: list[str] = []
    for label, keys in checks:
        before: Any = baseline
        after: Any = current
        for key in keys:
            before = before.get(key) if isinstance(before, dict) else None
            after = after.get(key) if isinstance(after, dict) else None
        if before != after:
            notes.append(f"**{label} differs**: baseline `{before}`, current `{after}`.")
    return notes


def render_comparison(baseline: Report, current: Report) -> str:
    """Render the full comparison document."""
    lines: list[str] = [
        "# DocSight MENA — evaluation comparison",
        "",
        "Generated by `python -m evaluation.compare` from two report JSON files. "
        "Every number here is read from those files; none is typed by hand.",
        "",
        "| | Baseline | Current |",
        "|---|---|---|",
        f"| Run ID | `{baseline.get('run_id')}` | `{current.get('run_id')}` |",
        f"| Git commit | `{baseline.get('git_commit')}` | `{current.get('git_commit')}` |",
        f"| Generated | {baseline.get('generated_at_utc')} | {current.get('generated_at_utc')} |",
        f"| Provider | `{baseline.get('environment', {}).get('provider')}` | "
        f"`{current.get('environment', {}).get('provider')}` |",
        f"| Device | `{baseline.get('environment', {}).get('device')}` | "
        f"`{current.get('environment', {}).get('device')}` |",
        f"| Corpus | `{baseline.get('corpus', {}).get('version')}`, "
        f"{baseline.get('corpus', {}).get('total_documents')} docs | "
        f"`{current.get('corpus', {}).get('version')}`, "
        f"{current.get('corpus', {}).get('total_documents')} docs |",
        f"| Succeeded / attempted | {baseline.get('n_succeeded')}/{baseline.get('n_attempted')} | "
        f"{current.get('n_succeeded')}/{current.get('n_attempted')} |",
        "",
    ]

    notes = _comparability_notes(baseline, current)
    if notes:
        lines += ["## Comparability", "", *(f"- {note}" for note in notes), ""]
    else:
        lines += [
            "## Comparability",
            "",
            "- Same corpus, same provider, same device, same document count. The two "
            "runs measured the same thing.",
            "",
        ]

    lines += [
        "## How to read this",
        "",
        "The OCR rows (CER, WER, digit error rate) measure **recognition**: they "
        "move only when the provider, its configuration or the rendered input "
        "changes. The field, line-item and arithmetic rows measure the **whole "
        "pipeline**, so a parser change moves them while the OCR rows stay "
        "still. A run where the OCR rows are unchanged and the field rows "
        "improve is a parser improvement and nothing else — that distinction is "
        "the point of keeping both in one table.",
        "",
        "## Overall",
        "",
        *_scope_table(baseline.get("overall", {}), current.get("overall", {})),
        "",
        "### Per field (overall)",
        "",
        *_per_field_table(baseline.get("overall", {}), current.get("overall", {})),
        "",
        "### Line-item cell accuracy by column (overall)",
        "",
        *_line_item_table(baseline.get("overall", {}), current.get("overall", {})),
        "",
    ]

    for language, title in (("en", "English"), ("ar", "Arabic"), ("mixed", "Mixed")):
        before_scope = baseline.get("by_language", {}).get(language, {})
        after_scope = current.get("by_language", {}).get(language, {})
        if not before_scope and not after_scope:
            continue
        lines += [
            f"## {title}",
            "",
            *_scope_table(before_scope, after_scope),
            "",
            f"### Per field ({title})",
            "",
            *_per_field_table(before_scope, after_scope),
            "",
            f"### Line-item cell accuracy by column ({title})",
            "",
            *_line_item_table(before_scope, after_scope),
            "",
        ]

    lines += [
        "## Document failures",
        "",
        f"- Baseline: {baseline.get('n_failed')} of {baseline.get('n_attempted')} attempted.",
        f"- Current: {current.get('n_failed')} of {current.get('n_attempted')} attempted.",
        "",
        "A document that raised in either pipeline run is excluded from every "
        "metric on that side, which changes denominators. Both counts are stated "
        "here so a comparison across different denominators is visible rather "
        "than hidden.",
        "",
        "## Caveats",
        "",
        *(f"- {caveat}" for caveat in current.get("caveats", [])),
        "",
    ]
    return "\n".join(lines) + "\n"


def _load(path: Path) -> Report:
    with path.open(encoding="utf-8") as handle:
        loaded: Report = json.load(handle)
    return loaded


def main(argv: list[str] | None = None) -> int:
    ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Compare two DocSight MENA evaluation reports.")
    parser.add_argument("--baseline", type=Path, default=DEFAULT_DIR / "baseline.json")
    parser.add_argument("--current", type=Path, default=DEFAULT_DIR / "latest.json")
    parser.add_argument("--out", type=Path, default=DEFAULT_DIR / "comparison.md")
    args = parser.parse_args(argv)

    for path in (args.baseline, args.current):
        if not path.is_file():
            print(f"error: {path} does not exist", file=sys.stderr)
            return 1

    markdown = render_comparison(_load(args.baseline), _load(args.current))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(markdown, encoding="utf-8")
    print(f"Comparison written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
