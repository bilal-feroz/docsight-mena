"""Numeric parsing for invoice amounts.

Money is where OCR errors become expensive: a dropped digit in a total is a 10x
error, while a dropped letter in a vendor name is cosmetic. Everything here
returns ``Decimal``, never ``float`` — binary floats cannot represent 0.07
exactly and an invoice total must not drift.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

from docsight.schemas.enums import Currency
from docsight.text.normalize import normalize_text

# Currency markers, checked against normalized text. NFKC folds U+FDFC (﷼ RIAL
# SIGN) to "ريال", so the Arabic spellings cover the ligature form too.
_CURRENCY_MARKERS: tuple[tuple[Currency, tuple[str, ...]], ...] = (
    (Currency.AED, ("aed", "د.إ", "درهم", "dirham", "dhs")),
    (Currency.SAR, ("sar", "ر.س", "ريال", "riyal", "rial")),
    (Currency.USD, ("usd", "$", "dollar", "دولار")),
)

# A run of digits with optional , . or space separators, optionally signed.
_NUMBER_RE = re.compile(r"[-+]?\d[\d\s.,]*\d|\d")
_TRAILING_SEPARATORS = ".,-+ "


def detect_currency(text: str) -> Currency | None:
    """Identify a currency from surrounding text.

    Returns ``None`` rather than guessing a default: an unknown currency is an
    extraction failure worth surfacing to a reviewer, not a value to invent.
    """
    haystack = normalize_text(text).casefold()
    for currency, markers in _CURRENCY_MARKERS:
        for marker in markers:
            if marker.isascii() and marker.isalpha():
                # Latin codes must match whole words. Substring matching on
                # three-letter codes fires inside ordinary prose - a vendor
                # address was enough to report SAR on a USD invoice.
                if re.search(rf"\b{re.escape(marker)}\b", haystack):
                    return currency
            elif marker in haystack:
                return currency
    return None


def _resolve_separators(raw: str) -> str:
    """Turn a mixed-separator numeric string into a plain decimal string.

    The rules, in order:

    1. Both ``.`` and ``,`` present -> whichever appears **last** is the decimal
       separator and the other is a thousands separator. Handles both
       ``12,450.00`` and the European ``12.450,00``.
    2. One separator appearing more than once -> thousands (``1.234.567``).
    3. One separator appearing once -> decimal **unless** it is followed by
       exactly three digits, in which case it is a thousands separator.

    Rule 3 is the genuinely ambiguous case: ``1.500`` is 1500 in European
    notation and 1.5 in US notation. Invoice amounts are far more often
    thousands-grouped than given to three decimal places, so thousands wins.
    Amounts with three decimals will be misread; that is a documented, bounded
    limitation rather than a silent guess.
    """
    text = raw.replace(" ", "")
    has_dot = "." in text
    has_comma = "," in text

    if has_dot and has_comma:
        decimal_sep = "." if text.rfind(".") > text.rfind(",") else ","
        thousands_sep = "," if decimal_sep == "." else "."
        return text.replace(thousands_sep, "").replace(decimal_sep, ".")

    for sep in (".", ","):
        if text.count(sep) > 1:
            return text.replace(sep, "")

    for sep in (".", ","):
        if text.count(sep) == 1:
            _, _, after = text.partition(sep)
            if len(after) == 3:
                return text.replace(sep, "")
            return text.replace(sep, ".")

    return text


def parse_decimal(text: str | None) -> Decimal | None:
    """Extract a decimal amount from free text.

    Handles Arabic-Indic digits, Arabic numeric separators, currency symbols and
    accounting-style negatives. Returns ``None`` when no number is present —
    callers must treat that as "not found", never as zero.
    """
    if text is None:
        return None

    normalized = normalize_text(text)
    if not normalized:
        return None

    # Accounting convention: (1,234.56) means -1234.56.
    #
    # The parentheses must wrap the WHOLE value. Testing for a stray '(' anywhere
    # turns "VAT (15%): SAR 9,545.33" into -9545.33, because the rate's brackets
    # are read as an accounting negative. Observed on real extraction output.
    stripped = normalized.strip()
    is_parenthesised = stripped.startswith("(") and stripped.endswith(")")

    match = _NUMBER_RE.search(normalized)
    if match is None:
        return None

    # The sign must be read BEFORE stripping separators: `_TRAILING_SEPARATORS`
    # contains '-', and str.strip() removes from both ends, so stripping first
    # would silently discard the leading minus and turn -1234.56 into 1234.56.
    matched = match.group(0)
    sign = -1 if matched.lstrip().startswith("-") or is_parenthesised else 1

    candidate = matched.strip(_TRAILING_SEPARATORS)
    if not candidate:
        return None

    try:
        value = Decimal(_resolve_separators(candidate))
    except (InvalidOperation, ValueError):
        return None
    return value * sign


def parse_percentage(text: str | None) -> Decimal | None:
    """Extract a percentage rate, e.g. ``"VAT (5%)"`` -> ``Decimal("5")``.

    Used to cross-check the VAT line: AED invoices carry 5% and SAR invoices
    15%, so a parsed rate that disagrees with the computed
    ``vat_amount / subtotal`` is strong evidence of a misread amount.
    """
    if text is None:
        return None
    normalized = normalize_text(text)
    if "%" not in normalized:
        return None
    before_percent = normalized.split("%")[0]
    return parse_decimal(before_percent)


# A token that is *only* a rate annotation: `5%`, `(5%)`, `15 %`, `%5`, `[15%]`,
# and — after `normalize_text` folds `٪` to `%` and Arabic-Indic digits to ASCII
# — their Arabic equivalents `٥٪` and `(١٥٪)`.
#
# Anchored on purpose. This must not fire on `VAT 5%` or on `5% discount`: the
# question it answers is "is this whole token a rate and nothing else", which is
# what makes it safe to drop the token from a value region.
_RATE_ANNOTATION_RE = re.compile(
    r"^[(\[{]?\s*(?:%\s*(?P<before>\d+(?:[.,]\d+)?)|(?P<after>\d+(?:[.,]\d+)?)\s*%)\s*[)\]}]?$"
)


def parse_rate_annotation(text: str | None) -> Decimal | None:
    """Parse a token that is *entirely* a percentage rate.

    Returns the rate for ``"5%"``, ``"(5%)"``, ``"١٥٪"`` and friends, and
    ``None`` for everything else — including text that merely *contains* a
    percentage, such as ``"VAT (5%)"``.

    This exists because a Gulf invoice's VAT line prints the rate beside the
    amount, and reading order does not guarantee which comes first. Measured on
    the bilingual layout, the value region for the VAT label is
    ``(5%) AED 8,217.18``; taking the first number in it yields ``5``, a rate
    reported as money. The rate is real information — it is recorded as a note
    and used to cross-check the amount — but it is never the amount.
    """
    if text is None:
        return None
    match = _RATE_ANNOTATION_RE.match(normalize_text(text).strip())
    if match is None:
        return None
    digits = match.group("before") or match.group("after")
    return parse_decimal(digits)


def is_rate_annotation(text: str | None) -> bool:
    """True when the whole token is a percentage rate and nothing else."""
    return parse_rate_annotation(text) is not None


def is_amount_token(text: str | None) -> bool:
    """True when this single token carries a monetary amount.

    Stricter than :func:`looks_numeric`, which asks whether text is *mostly*
    digits and is right for telling an amount column from a description column.
    Here the question is "is this token the money itself", and one letter is
    enough to say no: EasyOCR reads ``SAR`` as ``$4R``, which `looks_numeric`
    accepts (one digit, one letter) and whose stray ``4`` then becomes the
    extracted amount. Measured on `eval-en-001` and `eval-en-007`, where
    ``$4R 145,503. 00`` was reported as ``Decimal('4')``.

    A currency *symbol* is not a letter, so ``$1,234.56`` still qualifies.
    """
    if text is None:
        return False
    if is_rate_annotation(text):
        return False
    normalized = normalize_text(text)
    if not normalized or any(char.isalpha() for char in normalized):
        return False
    return parse_decimal(normalized) is not None


def select_amount_text(text: str | None) -> str | None:
    """Pick the substring of ``text`` that carries the monetary amount.

    :func:`parse_decimal` takes the **first** number it finds, which is right
    for a clean value and wrong when OCR fuses a garbled currency word onto the
    amount. Measured: EasyOCR returns ``SAR 145,503.00`` as the *single* token
    ``$4R 145,503. 00``, so the first number in it is the ``4`` from ``$4R``,
    and `eval-en-001`, `-007` and `-009` reported their subtotal, VAT and total
    as ``Decimal('4')``. Token-level filtering cannot reach this — there is only
    one token.

    Among the numeric runs the one with the most digits wins, ties going to the
    earliest. An amount carries more digits than the debris around it, and a
    stray digit from a mangled three-letter currency code cannot outweigh one.

    A fully parenthesised value is returned unchanged, because the brackets are
    the accounting negative sign and slicing them off would silently flip a
    credit note's sign.
    """
    if text is None:
        return None
    normalized = normalize_text(text).strip()
    if not normalized:
        return None
    if normalized.startswith("(") and normalized.endswith(")"):
        return normalized

    runs = [match.group(0) for match in _NUMBER_RE.finditer(normalized)]
    if not runs:
        return None
    return max(runs, key=lambda run: sum(char.isdigit() for char in run))


def format_decimal(value: Decimal, *, places: int = 2) -> str:
    """Render a decimal with fixed places, for display and export."""
    quantized = value.quantize(Decimal(10) ** -places)
    return f"{quantized:f}"


def looks_numeric(text: str) -> bool:
    """True when the text is predominantly a number.

    Used by table reconstruction to tell an amount column from a description
    column without relying on position, which varies between RTL and LTR
    layouts.
    """
    normalized = normalize_text(text)
    if not normalized:
        return False
    digits = sum(char.isdigit() for char in normalized)
    letters = sum(char.isalpha() for char in normalized)
    return digits > 0 and digits >= letters
