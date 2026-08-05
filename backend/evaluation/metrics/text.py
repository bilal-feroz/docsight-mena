"""OCR text-quality metrics: CER, WER, and Arabic/ASCII digit error rate.

All three are Levenshtein alignments computed via ``jiwer``'s alignment engine,
but the ratio is computed here rather than trusted from ``jiwer.cer``/``jiwer.wer``
directly. Verified by hand: ``jiwer.cer("", "abc")`` returns ``3`` — the raw edit
distance, not a ratio — because dividing by a zero-length reference is undefined
and jiwer silently falls back to the operation count instead of raising. Taking
that at face value would report an impossible "300% error rate" as if it were a
real measurement. Every function below treats an empty reference as **not
applicable** and returns ``None``, never a number.

Reference and hypothesis are both normalized with
:func:`docsight.text.normalize_text` before comparison — the same function the
runtime pipeline uses on OCR output — so a metric here can never drift from what
the system actually does with the text (docs/evaluation-plan.md).
"""

from __future__ import annotations

from dataclasses import dataclass

import jiwer

from docsight.text import normalize_text

# Arabic-Indic (٠-٩) and Extended Arabic-Indic/Persian (۰-۹) digits are folded to
# ASCII by normalize_text, so after normalization the only digit characters left
# in either string are plain ASCII 0-9.
_ASCII_DIGITS = frozenset("0123456789")


@dataclass(frozen=True)
class ErrorRateResult:
    """One alignment's error rate plus the counts it was computed from.

    Keeping the raw counts alongside the ratio is what makes a report
    reviewable: a reader can recompute ``error_rate`` themselves and see it
    matches, rather than trusting an opaque float.
    """

    error_rate: float
    substitutions: int
    deletions: int
    insertions: int
    hits: int
    reference_length: int


def _ratio(substitutions: int, deletions: int, insertions: int, reference_length: int) -> float:
    return (substitutions + deletions + insertions) / reference_length


def character_error_rate(reference: str, hypothesis: str) -> ErrorRateResult | None:
    """Character-level error rate after shared normalization.

    Returns ``None`` when the normalized reference is empty — there is nothing
    to measure error against, and reporting 0.0 would falsely claim a perfect
    score while reporting jiwer's raw edit-distance fallback would fabricate an
    impossible ratio.
    """
    ref = normalize_text(reference)
    hyp = normalize_text(hypothesis)
    if not ref:
        return None

    out = jiwer.process_characters(ref, hyp)
    length = out.hits + out.substitutions + out.deletions
    return ErrorRateResult(
        error_rate=_ratio(out.substitutions, out.deletions, out.insertions, length),
        substitutions=out.substitutions,
        deletions=out.deletions,
        insertions=out.insertions,
        hits=out.hits,
        reference_length=length,
    )


def word_error_rate(reference: str, hypothesis: str) -> ErrorRateResult | None:
    """Word-level error rate after shared normalization.

    Word boundaries are whitespace, for both Arabic and English — jiwer's
    default tokenizer. Arabic script has no reliable word-boundary signal
    besides whitespace in the first place, so this is not a simplification
    relative to some more correct alternative; it is the correct approach.
    """
    ref = normalize_text(reference)
    hyp = normalize_text(hypothesis)
    if not ref.strip():
        return None

    out = jiwer.process_words(ref, hyp)
    length = out.hits + out.substitutions + out.deletions
    return ErrorRateResult(
        error_rate=_ratio(out.substitutions, out.deletions, out.insertions, length),
        substitutions=out.substitutions,
        deletions=out.deletions,
        insertions=out.insertions,
        hits=out.hits,
        reference_length=length,
    )


def _digits_only(text: str) -> str:
    return "".join(char for char in normalize_text(text) if char in _ASCII_DIGITS)


@dataclass(frozen=True)
class PooledErrorRate:
    """Corpus-level error rate, pooled from several documents' results.

    Pooling the raw edit-operation counts and dividing once — rather than
    averaging each document's already-computed ratio — is the standard
    corpus-level definition and the only one that does not silently over-weight
    short documents relative to long ones. A one-word document with a single
    substitution has a 100% CER on its own; averaging that 1.0 in alongside a
    500-character document's 0.02 would let the short document dominate the
    corpus average despite contributing almost no signal.
    """

    error_rate: float | None
    n_documents: int
    n_documents_scored: int
    """Documents with a non-empty reference, i.e. documents that actually
    contributed to ``error_rate``. Can be less than ``n_documents``."""
    total_reference_length: int
    total_errors: int


def pool_error_rates(results: list[ErrorRateResult | None]) -> PooledErrorRate:
    """Pool several documents' :class:`ErrorRateResult` into one corpus rate.

    Entries that are ``None`` (an empty reference — nothing to score) are
    counted in ``n_documents`` but excluded from the pooled ratio, the same
    "not applicable, not zero" rule the per-document functions use.
    """
    scored = [result for result in results if result is not None]
    total_length = sum(result.reference_length for result in scored)
    total_errors = sum(
        result.substitutions + result.deletions + result.insertions for result in scored
    )

    return PooledErrorRate(
        error_rate=(total_errors / total_length) if total_length else None,
        n_documents=len(results),
        n_documents_scored=len(scored),
        total_reference_length=total_length,
        total_errors=total_errors,
    )


def digit_error_rate(reference: str, hypothesis: str) -> ErrorRateResult | None:
    """Character error rate restricted to digit characters.

    The metric that matters most for invoices. A dropped digit in a total is a
    10x error in the amount; a dropped letter in a vendor name is cosmetic. A
    blended CER cannot distinguish the two — this can.

    "Where applicable": returns ``None`` when the reference contains no digits
    at all, rather than a misleading 0.0.
    """
    ref_digits = _digits_only(reference)
    hyp_digits = _digits_only(hypothesis)
    if not ref_digits:
        return None

    out = jiwer.process_characters(ref_digits, hyp_digits)
    length = out.hits + out.substitutions + out.deletions
    return ErrorRateResult(
        error_rate=_ratio(out.substitutions, out.deletions, out.insertions, length),
        substitutions=out.substitutions,
        deletions=out.deletions,
        insertions=out.insertions,
        hits=out.hits,
        reference_length=length,
    )
