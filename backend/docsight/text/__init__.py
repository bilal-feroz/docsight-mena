"""Arabic and English text processing.

Shared by the extraction pipeline and the evaluation harness so that scoring and
runtime normalization cannot drift apart.
"""

from docsight.text.dates import is_date_ambiguous, parse_date
from docsight.text.normalize import (
    collapse_whitespace,
    fold_digits,
    fold_numeric_punctuation,
    fold_perso_arabic,
    fold_presentation_forms,
    normalize_for_matching,
    normalize_text,
    strip_diacritics,
    strip_invisible,
    strip_tatweel,
)
from docsight.text.numbers import (
    detect_currency,
    format_decimal,
    is_amount_token,
    is_rate_annotation,
    looks_numeric,
    parse_decimal,
    parse_percentage,
    parse_rate_annotation,
    select_amount_text,
)
from docsight.text.script import (
    detect_language,
    detect_script,
    is_arabic_char,
    is_digit_char,
    is_latin_char,
    split_by_script,
)

__all__ = [
    "collapse_whitespace",
    "detect_currency",
    "detect_language",
    "detect_script",
    "fold_digits",
    "fold_numeric_punctuation",
    "fold_perso_arabic",
    "fold_presentation_forms",
    "format_decimal",
    "is_amount_token",
    "is_arabic_char",
    "is_date_ambiguous",
    "is_digit_char",
    "is_latin_char",
    "is_rate_annotation",
    "looks_numeric",
    "normalize_for_matching",
    "normalize_text",
    "parse_date",
    "parse_decimal",
    "parse_percentage",
    "parse_rate_annotation",
    "select_amount_text",
    "split_by_script",
    "strip_diacritics",
    "strip_invisible",
    "strip_tatweel",
]
