"""Date parsing for Arabic and English invoices.

Deliberately hand-written rather than delegated to a general-purpose parser.
A permissive parser will happily interpret ``03/04/2026`` as either 3 April or
4 March and give no signal that it guessed. Here the ambiguity is resolved by an
explicit, documented, testable rule, and genuinely unparseable input returns
``None`` instead of a plausible wrong date.
"""

from __future__ import annotations

import re
from datetime import date

from docsight.text.normalize import normalize_for_matching, normalize_text

# Two-digit years: invoices are contemporary documents, so 26 means 2026.
# Years above the pivot fall back to the 1900s for the rare historical scan.
_TWO_DIGIT_YEAR_PIVOT = 70

_MONTH_NAMES: dict[str, int] = {}


def _register_months(names: dict[int, tuple[str, ...]]) -> None:
    for month, spellings in names.items():
        for spelling in spellings:
            _MONTH_NAMES[normalize_for_matching(spelling)] = month


# English, full and abbreviated.
_register_months(
    {
        1: ("january", "jan"),
        2: ("february", "feb"),
        3: ("march", "mar"),
        4: ("april", "apr"),
        5: ("may",),
        6: ("june", "jun"),
        7: ("july", "jul"),
        8: ("august", "aug"),
        9: ("september", "sep", "sept"),
        10: ("october", "oct"),
        11: ("november", "nov"),
        12: ("december", "dec"),
    }
)

# Arabic. Two systems are in active use across the region and invoices use both:
# the Gulf/Egyptian transliterations and the Levantine traditional names.
_register_months(
    {
        1: ("يناير", "كانون الثاني"),
        2: ("فبراير", "شباط"),
        3: ("مارس", "آذار"),
        4: ("أبريل", "ابريل", "نيسان"),
        5: ("مايو", "أيار"),
        6: ("يونيو", "يونية", "حزيران"),
        7: ("يوليو", "يولية", "تموز"),
        8: ("أغسطس", "اغسطس", "آب"),
        9: ("سبتمبر", "أيلول"),
        10: ("أكتوبر", "اكتوبر", "تشرين الأول"),
        11: ("نوفمبر", "تشرين الثاني"),
        12: ("ديسمبر", "كانون الأول"),
    }
)

# Separator between **numeric** date components. Beyond the conventional
# `-`, `/` and `.` this accepts `|` and `\`, and a short run of them.
#
# Measured, not guessed: EasyOCR reads the `/` in a rendered date as `|` on this
# corpus, sometimes doubling it — `14/05|2026`, `26|11|2026`, `22|02/2026`,
# `28/06|/2026`, `08/01//|2026` all appear in reports/evaluation/failures.json.
# Rejecting those loses a date the page plainly carries.
#
# This is deliberately **not** a global pipe substitution. A pipe is accepted
# only here, wedged between two runs of digits that must then survive
# `_safe_date`; a pipe anywhere else in the text is left exactly as OCR read it.
# The run is bounded rather than `+` so a long ASCII-art rule of `|` characters
# cannot be read as a date.
_NUMERIC_SEPARATOR = r"[-/.|\\]{1,3}"

_ISO_RE = re.compile(
    rf"\b(\d{{4}}){_NUMERIC_SEPARATOR}(\d{{1,2}}){_NUMERIC_SEPARATOR}(\d{{1,2}})\b"
)
_NUMERIC_RE = re.compile(
    rf"\b(\d{{1,2}}){_NUMERIC_SEPARATOR}(\d{{1,2}}){_NUMERIC_SEPARATOR}(\d{{2,4}})\b"
)
_DAY_MONTH_NAME_RE = re.compile(r"\b(\d{1,2})\s+([^\d\s]+(?:\s+[^\d\s]+)?)\s+(\d{2,4})\b")
_MONTH_NAME_DAY_RE = re.compile(r"\b([^\d\s]+)\s+(\d{1,2})\s*,?\s+(\d{2,4})\b")


def _expand_year(year: int) -> int:
    if year >= 100:
        return year
    return 2000 + year if year < _TWO_DIGIT_YEAR_PIVOT else 1900 + year


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(_expand_year(year), month, day)
    except ValueError:
        return None


def _lookup_month(name: str) -> int | None:
    return _MONTH_NAMES.get(normalize_for_matching(name))


def parse_date(text: str | None, *, day_first: bool = True) -> date | None:
    """Parse a date from free text.

    ``day_first`` defaults to ``True``: DD/MM/YYYY is the dominant convention
    across the Gulf and wider MENA region, which is this project's target.

    Ambiguity is resolved as follows. When one component exceeds 12 the reading
    is forced regardless of ``day_first`` — ``25/03/2026`` can only be 25 March.
    Only when both components are 12 or under does ``day_first`` decide, and
    that case is genuinely undecidable from the string alone.

    Numeric components may be separated by an OCR-plausible separator run
    (``|`` and ``\\`` alongside ``-/.``) — see ``_NUMERIC_SEPARATOR``. Validation
    is unchanged: a tolerated separator buys nothing if the components do not
    form a real calendar date, and ``None`` is still returned rather than a
    guess.
    """
    if text is None:
        return None
    normalized = normalize_text(text)
    if not normalized:
        return None

    # 1. ISO-like, unambiguous.
    match = _ISO_RE.search(normalized)
    if match:
        year, month, day = (int(g) for g in match.groups())
        parsed = _safe_date(year, month, day)
        if parsed:
            return parsed

    # 2. Numeric with a trailing year.
    match = _NUMERIC_RE.search(normalized)
    if match:
        first, second, year = (int(g) for g in match.groups())
        if first > 12:  # can only be a day
            parsed = _safe_date(year, second, first)
        elif second > 12:  # can only be a day
            parsed = _safe_date(year, first, second)
        elif day_first:
            parsed = _safe_date(year, second, first)
        else:
            parsed = _safe_date(year, first, second)
        if parsed:
            return parsed

    # 3. "4 August 2026" / "٤ أغسطس ٢٠٢٦"
    match = _DAY_MONTH_NAME_RE.search(normalized)
    if match:
        day_str, month_name, year_str = match.groups()
        named_month = _lookup_month(month_name)
        if named_month is not None:
            parsed = _safe_date(int(year_str), named_month, int(day_str))
            if parsed:
                return parsed

    # 4. "August 4, 2026"
    match = _MONTH_NAME_DAY_RE.search(normalized)
    if match:
        month_name, day_str, year_str = match.groups()
        named_month = _lookup_month(month_name)
        if named_month is not None:
            parsed = _safe_date(int(year_str), named_month, int(day_str))
            if parsed:
                return parsed

    return None


def is_date_ambiguous(text: str | None) -> bool:
    """True when a numeric date could be read either day-first or month-first.

    Surfaced to the reviewer: an ambiguous date is a legitimate reason to ask a
    human, and silently applying a regional default without flagging it is how
    a system quietly books an invoice to the wrong month.
    """
    if text is None:
        return False
    normalized = normalize_text(text)
    if _ISO_RE.search(normalized):
        return False
    match = _NUMERIC_RE.search(normalized)
    if not match:
        return False
    first, second, _ = (int(g) for g in match.groups())
    return first <= 12 and second <= 12 and first != second
