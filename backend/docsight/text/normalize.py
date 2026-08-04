"""Arabic and English text normalization.

Two distinct levels, and keeping them distinct matters:

``normalize_text``
    Conservative and meaning-preserving. Folds presentation forms, digits and
    invisible characters. This is what lands in ``OcrToken.normalized_text`` and
    what OCR character error rate is measured against. Over-normalising here
    would flatter the CER by erasing real recognition errors.

``normalize_for_matching``
    Aggressive. Additionally strips diacritics, unifies alef/yeh/teh-marbuta
    variants, drops punctuation and case-folds. Only ever used to compare a
    token against a *label dictionary*, never to produce output.

The same functions are imported by the pipeline and by the evaluation harness,
so scoring and runtime cannot drift apart.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping

# --- invisible characters -------------------------------------------------
# Bidi controls and zero-width characters survive OCR and copy-paste, and break
# string equality in ways that are invisible in a terminal. Removed first.
_INVISIBLE = {
    "​",  # zero-width space
    "‌",  # zero-width non-joiner
    "‍",  # zero-width joiner
    "‎",  # left-to-right mark
    "‏",  # right-to-left mark
    "‪",  # LTR embedding
    "‫",  # RTL embedding
    "‬",  # pop directional formatting
    "‭",  # LTR override
    "‮",  # RTL override
    "⁦",  # LTR isolate
    "⁧",  # RTL isolate
    "⁨",  # first-strong isolate
    "⁩",  # pop directional isolate
    "﻿",  # BOM / zero-width no-break space
}
_INVISIBLE_RE = re.compile("[" + "".join(_INVISIBLE) + "]")

# --- digits ---------------------------------------------------------------
# Arabic-Indic (U+0660-0669) and Extended Arabic-Indic / Persian (U+06F0-06F9).
# Folding these is not cosmetic: an invoice total written ٤٥٠ must compare equal
# to 450, and probing showed OCR dropping an Arabic-Indic digit outright.
_DIGIT_MAP = {
    **{chr(0x0660 + i): str(i) for i in range(10)},
    **{chr(0x06F0 + i): str(i) for i in range(10)},
}

# --- numeric punctuation --------------------------------------------------
# U+066B ARABIC DECIMAL SEPARATOR renders like a comma but means a decimal
# point. Mapping it to ',' would turn 12٫5 into 125 - a 10x error in a total.
_NUMERIC_PUNCT_MAP = {
    "٫": ".",  # arabic decimal separator
    "٬": ",",  # arabic thousands separator
    "،": ",",  # arabic comma
    "؛": ";",  # arabic semicolon
    "؟": "?",  # arabic question mark
    "٪": "%",  # arabic percent sign
    "−": "-",  # minus sign
    "–": "-",  # en dash
    "—": "-",  # em dash
    " ": " ",  # non-breaking space
    " ": " ",  # figure space
    " ": " ",  # narrow no-break space
}

# --- Arabic diacritics ----------------------------------------------------
#   064B-0652  tanween, harakat, shadda, sukun
#   0653-0655  maddah / hamza above and below
#   0670       superscript alef
#   06D6-06ED  Quranic annotation marks
_DIACRITICS_RE = re.compile("[ً-ٰٕۖ-ۭ]")

_TATWEEL = "ـ"

# --- Perso-Arabic letter variants -----------------------------------------
# These are *encoding* variants of Arabic letters, not different letters: in
# almost every font they render identically, and Arabic-language text that uses
# them is simply mis-encoded.
#
# Folding them belongs in the conservative normalizer, not the matching one, for
# a concrete reason: NFKC itself emits them. Normalising U+FDFC (﷼ RIAL SIGN)
# yields "ریال" with Farsi yeh U+06CC, which then compares unequal to an
# ordinary "ريال" written with Arabic yeh U+064A. Without this fold, NFKC output
# is not self-consistent with the rest of the corpus and normalization is not
# idempotent. Verified, not assumed.
_PERSO_ARABIC_FOLD_MAP = {
    "ی": "ي",  # U+06CC farsi yeh   -> U+064A arabic yeh
    "ک": "ك",  # U+06A9 keheh       -> U+0643 arabic kaf
    "ھ": "ه",  # U+06BE heh doachashmee -> U+0647 heh
}

# --- letter variants (matching only) --------------------------------------
# Lossy by design. Applied only when comparing against label dictionaries,
# because OCR confuses these forms constantly and a label lookup should not
# fail on a hamza.
_LETTER_FOLD_MAP = {
    "أ": "ا",  # أ -> ا
    "إ": "ا",  # إ -> ا
    "آ": "ا",  # آ -> ا
    "ٱ": "ا",  # ٱ -> ا
    "ى": "ي",  # ى -> ي
    "ة": "ه",  # ة -> ه
    "ؤ": "و",  # ؤ -> و
    "ئ": "ي",  # ئ -> ي
}

_PUNCT_RE = re.compile(r"[^\w\s]", re.UNICODE)
_WHITESPACE_RE = re.compile(r"\s+")


def _translate(text: str, mapping: Mapping[str, str]) -> str:
    # str.maketrans is typed as accepting dict[str, str | int | None], and dict
    # is invariant, so a dict[str, str] is not assignable. Widening the value
    # type here is the type-safe fix rather than an ignore comment.
    table: dict[str, str | int | None] = dict(mapping)
    return text.translate(str.maketrans(table))


def strip_invisible(text: str) -> str:
    """Remove bidi controls and zero-width characters."""
    return _INVISIBLE_RE.sub("", text)


def fold_digits(text: str) -> str:
    """Convert Arabic-Indic and Persian digits to ASCII."""
    return _translate(text, _DIGIT_MAP)


def fold_numeric_punctuation(text: str) -> str:
    """Map Arabic numeric punctuation and Unicode dashes to ASCII equivalents."""
    return _translate(text, _NUMERIC_PUNCT_MAP)


def strip_diacritics(text: str) -> str:
    """Remove Arabic harakat and Quranic marks."""
    return _DIACRITICS_RE.sub("", text)


def strip_tatweel(text: str) -> str:
    """Remove the Arabic kashida, a purely typographic letter extender."""
    return text.replace(_TATWEEL, "")


def fold_perso_arabic(text: str) -> str:
    """Unify Perso-Arabic letter variants with their Arabic equivalents."""
    return _translate(text, _PERSO_ARABIC_FOLD_MAP)


def fold_presentation_forms(text: str) -> str:
    """Convert Arabic Presentation Forms to standard Unicode.

    NFKC maps the U+FB50-FDFF and U+FE70-FEFF blocks back to base letters and
    decomposes the lam-alef ligature U+FEFB into U+0644 U+0627.

    This matters because the synthetic generator *renders* presentation forms
    (Pillow has no RAQM on Windows, so shaping is done in Python — ADR-0006).
    Ground truth is stored in logical order and standard Unicode, so any
    provider that returns presentation forms must be folded back before
    comparison or every Arabic string would score as wrong.
    """
    return unicodedata.normalize("NFKC", text)


def collapse_whitespace(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text).strip()


def normalize_text(text: str) -> str:
    """Conservative, meaning-preserving normalization.

    Order is deliberate: invisibles are removed first so they cannot interfere
    with NFKC, then presentation forms are folded, then digits and numeric
    punctuation. Diacritics and letter variants are **not** touched — they carry
    meaning and stripping them here would inflate OCR accuracy scores.
    """
    text = strip_invisible(text)
    text = fold_presentation_forms(text)
    text = fold_perso_arabic(text)
    text = strip_tatweel(text)
    text = fold_digits(text)
    text = fold_numeric_punctuation(text)
    return collapse_whitespace(text)


def normalize_for_matching(text: str, *, keep_digits: bool = True) -> str:
    """Aggressive normalization for label-dictionary lookup only.

    Lossy on purpose. ``"الرقم الضريبي:"``, ``"الرَّقم الضريبى"`` and
    ``"الرقم  الضريبي"`` all collapse to the same key, which is what makes
    fuzzy label matching tolerant of the diacritic and alef/yeh confusions OCR
    produces constantly.

    Never use the result as an output value.
    """
    text = normalize_text(text)
    text = strip_diacritics(text)
    text = _translate(text, _LETTER_FOLD_MAP)
    text = _PUNCT_RE.sub(" ", text)
    if not keep_digits:
        text = re.sub(r"\d+", " ", text)
    return collapse_whitespace(text).casefold()
