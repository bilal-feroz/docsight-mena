"""Script detection.

Used to decide reading direction, to route tokens to the right normalizer, and
to report OCR error rates separately for Arabic and Latin text — a blended
character error rate hides the fact that Arabic is the weaker half.
"""

from __future__ import annotations

from docsight.schemas.enums import Language, Script

# Arabic script blocks.
#   0600-06FF  Arabic
#   0750-077F  Arabic Supplement
#   08A0-08FF  Arabic Extended-A
#   FB50-FDFF  Arabic Presentation Forms-A
#   FE70-FEFF  Arabic Presentation Forms-B
_ARABIC_RANGES: tuple[tuple[int, int], ...] = (
    (0x0600, 0x06FF),
    (0x0750, 0x077F),
    (0x08A0, 0x08FF),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)

# Latin: ASCII letters plus Latin-1 Supplement and Extended-A/B.
_LATIN_RANGES: tuple[tuple[int, int], ...] = (
    (0x0041, 0x005A),
    (0x0061, 0x007A),
    (0x00C0, 0x024F),
)

# ASCII, Arabic-Indic (٠-٩) and Extended Arabic-Indic / Persian (۰-۹).
_DIGIT_RANGES: tuple[tuple[int, int], ...] = (
    (0x0030, 0x0039),
    (0x0660, 0x0669),
    (0x06F0, 0x06F9),
)


def _in_ranges(code: int, ranges: tuple[tuple[int, int], ...]) -> bool:
    return any(low <= code <= high for low, high in ranges)


def is_arabic_char(char: str) -> bool:
    return _in_ranges(ord(char), _ARABIC_RANGES)


def is_latin_char(char: str) -> bool:
    return _in_ranges(ord(char), _LATIN_RANGES)


def is_digit_char(char: str) -> bool:
    """True for ASCII, Arabic-Indic and Extended Arabic-Indic digits."""
    return _in_ranges(ord(char), _DIGIT_RANGES)


def detect_script(text: str) -> Script:
    """Classify a token's script.

    Digits are treated as **neutral**: ``"٤٥٠ درهم"`` is Arabic, not mixed, and
    ``"AED 450"`` is Latin. Only the presence of both Arabic *letters* and Latin
    *letters* makes a token mixed. Without this rule almost every invoice token
    would classify as mixed and the distinction would carry no information.
    """
    arabic = latin = digits = 0
    for char in text:
        if is_digit_char(char):
            digits += 1
        elif is_arabic_char(char):
            arabic += 1
        elif is_latin_char(char):
            latin += 1

    if arabic and latin:
        return Script.MIXED
    if arabic:
        return Script.ARAB
    if latin:
        return Script.LATN
    if digits:
        return Script.DIGIT
    return Script.OTHER


def split_by_script(text: str) -> list[str]:
    """Split into maximal runs of the same letter script; digits/punctuation neutral.

    Exists for exactly one purpose: recovering a fuzzy label match when an OCR
    detector has fused two adjacent different-script words into one token — the
    only way a token legitimately mixes Arabic and Latin *letters* in this
    domain, since no real word does. Measured: EasyOCR returns the bilingual
    label ``"Bill To / فاتورة إلى"`` as a single detection on every mixed
    document, and the merged text is too long relative to either half's
    dictionary spelling to ever clear a fuzzy-match threshold as a whole.
    Splitting at the script boundary and testing each half on its own recovers
    both real spellings.

    A digit or punctuation character never starts or ends a run on its own; it
    attaches to whichever scripted run is already open, matching how
    ``word_direction`` treats digits as directionally neutral elsewhere.
    Leading neutral characters (before any letter) are dropped, since there is
    no run yet for them to attach to.
    """
    runs: list[str] = []
    current: list[str] = []
    current_script: Script | None = None

    for char in text:
        if is_arabic_char(char):
            script = Script.ARAB
        elif is_latin_char(char):
            script = Script.LATN
        else:
            script = None

        if script is None:
            if current:
                current.append(char)
            continue
        if current_script is None or script == current_script:
            current_script = script
            current.append(char)
        else:
            runs.append("".join(current).strip())
            current = [char]
            current_script = script

    if current:
        runs.append("".join(current).strip())
    return [run for run in runs if run]


def detect_language(texts: list[str], *, mixed_threshold: float = 0.15) -> Language:
    """Infer a document's dominant language from its tokens.

    A document counts as ``MIXED`` when the minority script holds at least
    ``mixed_threshold`` of the scripted tokens. The threshold exists because a
    single stray "TOTAL" on an otherwise Arabic invoice should not reclassify
    the document — but a genuine bilingual invoice must not be reported as
    monolingual either, since evaluation breaks results down by language and a
    misclassified document lands in the wrong bucket.
    """
    arabic = latin = 0
    for text in texts:
        script = detect_script(text)
        if script == Script.ARAB:
            arabic += 1
        elif script == Script.LATN:
            latin += 1
        elif script == Script.MIXED:
            arabic += 1
            latin += 1

    total = arabic + latin
    if total == 0:
        return Language.EN
    minority = min(arabic, latin)
    if minority / total >= mixed_threshold:
        return Language.MIXED
    return Language.AR if arabic > latin else Language.EN
