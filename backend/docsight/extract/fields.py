"""Per-field resolution from a page of OCR lines."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from rapidfuzz import fuzz

from docsight.extract.labels import DOCUMENT_TYPE_LABELS
from docsight.extract.matching import (
    LabelIndex,
    LabelMatch,
    join_tokens,
    tokens_below,
    tokens_confidence,
)
from docsight.schemas.enums import Currency, DocumentType, ExtractionMethod, Script
from docsight.schemas.geometry import BoundingBox
from docsight.schemas.invoice import ExtractedField
from docsight.schemas.ocr import OcrPage, OcrToken
from docsight.text import (
    detect_currency,
    detect_script,
    is_amount_token,
    is_date_ambiguous,
    is_rate_annotation,
    normalize_for_matching,
    normalize_text,
    parse_date,
    parse_decimal,
    parse_rate_annotation,
    select_amount_text,
)

FieldKind = Literal["text", "decimal", "date", "identifier"]


@dataclass(frozen=True)
class FieldSpec:
    """How one scalar field is found and parsed."""

    name: str
    kind: FieldKind
    block_label: bool = False
    """True when the value sits on the line *below* the label rather than beside
    it — the layout used for ``Bill To:`` and vendor address blocks."""


SCALAR_FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("invoice_number", "identifier"),
    FieldSpec("purchase_order_number", "identifier"),
    FieldSpec("issue_date", "date"),
    FieldSpec("due_date", "date"),
    FieldSpec("vendor_tax_registration_number", "identifier"),
    FieldSpec("customer_name", "text", block_label=True),
    FieldSpec("subtotal", "decimal"),
    FieldSpec("vat_amount", "decimal"),
    FieldSpec("total_amount", "decimal"),
    FieldSpec("payment_terms", "text"),
)


# Leading characters EasyOCR consistently substitutes for a capital I opening
# an identifier prefix. Measured across Arabic, English and mixed documents
# alike on eval-corpus-v2: "INV-2026-296984" -> "[NV-2026-296984" on 12/12
# Arabic and 12/12 mixed documents, plus multiple English ones - not a
# language-specific defect, a font/engine one.
_LEADING_BRACKET_CONFUSIONS: dict[str, str] = {"[": "I", "|": "I"}


# A real identifier prefix in this domain is 2-3 letters ("INV", "PO"). Capped
# well above that rather than tuned tight to it, so the guard is obviously a
# domain-shape check and not a literal allowlist of those two strings.
_MAX_PREFIX_LENGTH = 5


def _normalize_identifier(raw: str) -> str:
    """Correct known leading-character OCR confusions in an identifier.

    Scoped tightly to the letter-prefix before the first ``-`` (``INV-``,
    ``PO-``, the only two hyphenated identifier shapes in this domain) and
    only when that prefix is short and contains a real letter. Both guards
    matter, not just the letter one: a value-extraction defect elsewhere can
    hand this function a whole contaminated phrase with no dash in it at all
    (measured: ``vendor_tax_registration_number`` occasionally resolves to
    ``"Due Date:  28/06/2026"`` when it grabs the wrong line). Without the
    dash requirement, that whole phrase becomes "the prefix" and every ``0``
    in the date gets rewritten to ``O`` - corrupting an already-wrong value
    instead of leaving it alone. A pure-digit identifier such as a 15-digit
    TRN has no dash and no letter either way, so it was never at risk, but the
    guard is stated on shape, not on which field is being parsed.

    Two corrections, both measured on real OCR output:

    * A leading ``[`` or ``|`` is corrected to ``I`` - EasyOCR reads the
      capital I opening ``INV-`` as one of these consistently.
    * A ``0`` inside the (now known-short) alphabetic prefix is corrected to
      ``O`` - the same stack reads the letter O opening ``PO-`` as a zero
      (``PO-2026-0154`` -> ``P0-2026-0154``).

    Confidence is already high on every one of these (0.67-0.99) before this
    runs: the field was found, only its first character is wrong, and this is
    the difference between 0% and a correct field. ``value`` (raw OCR text) is
    never touched by this - only ``normalized_value`` is corrected, so the
    reviewer still sees exactly what the page said.
    """
    if "-" not in raw:
        return raw
    prefix, separator, rest = raw.partition("-")
    if not (1 <= len(prefix) <= _MAX_PREFIX_LENGTH and any(char.isalpha() for char in prefix)):
        return raw
    chars = list(prefix)
    if chars[0] in _LEADING_BRACKET_CONFUSIONS:
        chars[0] = _LEADING_BRACKET_CONFUSIONS[chars[0]]
    chars = ["O" if char == "0" else char for char in chars]
    return "".join(chars) + separator + rest


def _pick_identifier(tokens: list[OcrToken]) -> list[OcrToken]:
    """Narrow a value region down to the token that is actually an identifier.

    Invoice numbers, PO numbers and TRNs always contain digits. When the value
    region has picked up neighbouring words — a bilingual label's second half, or
    the start of the next field's block — the identifier is the longest
    digit-bearing token in it.

    Returning the whole region instead yields values like
    ``Due Date / 386379402654235``, which are wrong in a way that looks almost
    right and would quietly pass a loose comparison.
    """
    digit_bearing = [
        token
        for token in tokens
        if any(char.isdigit() for char in token.text) and len(token.text) >= 4
    ]
    if not digit_bearing:
        return tokens
    return [max(digit_bearing, key=lambda token: len(token.text))]


@dataclass(frozen=True)
class AmountRegion:
    """A value region narrowed down to the money in it."""

    tokens: list[OcrToken]
    rate: Decimal | None
    """A percentage read on the same line, e.g. the ``(5%)`` on a VAT line."""


def _pick_amount(tokens: list[OcrToken]) -> AmountRegion:
    """Narrow a value region down to the tokens carrying the monetary amount.

    Two things sit between a totals label and its amount and are not the amount.

    A **rate annotation**. Gulf invoices print the VAT line as
    ``VAT (5%)``, and on a bilingual layout the label matcher stops at the
    Arabic half, so the region reads ``(5%) AED 8,217.18`` and the first number
    in it is ``5``. Measured on the evaluation corpus with *perfect* OCR: every
    non-zero-rate mixed document reported its VAT as ``5``. The rate is real
    information, so it is returned rather than discarded — but it is never the
    amount. Arabic-only layouts put it after (``SAR 24,901.43 (15%)``), so
    dropping the token wherever it appears is the rule, not "drop the first".

    A **misread currency word**. EasyOCR reads ``SAR`` as ``$4R``, whose ``4``
    is then the first number in ``$4R 145,503. 00``. Skipping forward to the
    first token that carries no letters at all fixes that without needing a
    dictionary of every way a currency code can be misrecognised. When the
    engine returns the whole thing as *one* token — which is what it actually
    does on this corpus — there is no token boundary to cut on, and
    :func:`docsight.text.select_amount_text` handles it at the substring level
    instead.

    Everything from the first amount token onward is kept rather than just that
    token: OCR splits ``145,503.00`` into ``145,503.`` and ``00``, and taking a
    single token would silently drop the fractional part.
    """
    rate = next(
        (parsed for token in tokens if (parsed := parse_rate_annotation(token.text)) is not None),
        None,
    )
    remaining = [token for token in tokens if not is_rate_annotation(token.text)]
    start = next(
        (index for index, token in enumerate(remaining) if is_amount_token(token.text)), None
    )
    if start is None:
        return AmountRegion(tokens=remaining, rate=rate)
    return AmountRegion(tokens=remaining[start:], rate=rate)


def _parse(kind: FieldKind, raw: str) -> tuple[object | None, list[str]]:
    """Parse a raw value by field kind, returning the value and any notes."""
    notes: list[str] = []
    if kind == "decimal":
        parsed = parse_decimal(raw)
        if parsed is None:
            notes.append(f"could not parse a number from {raw!r}")
        return parsed, notes
    if kind == "date":
        parsed_date = parse_date(raw)
        if parsed_date is None:
            notes.append(f"could not parse a date from {raw!r}")
        elif is_date_ambiguous(raw):
            notes.append("date is ambiguous between day-first and month-first")
        return parsed_date, notes
    if kind == "identifier":
        normalized = _normalize_identifier(raw)
        if normalized != raw:
            notes.append(
                f"corrected a likely leading-character OCR misread: {raw!r} -> {normalized!r}"
            )
        return (normalized or None), notes
    return (raw or None), notes


def _candidate_tokens(
    page: OcrPage, index: LabelIndex, match: LabelMatch, spec: FieldSpec
) -> list[OcrToken]:
    """Tokens carrying the value for one label occurrence.

    The look-below fallback is restricted to fields declared ``block_label``.
    Applying it generally is actively harmful: ``TAX INVOICE`` in the title
    matches the ``Invoice #`` spelling (which normalizes to a bare ``invoice``)
    and has nothing beside it, so an unrestricted fallback claims the entire
    following line — returning the vendor name as the invoice number.

    A same-line field with no value beside its label has simply not been found,
    and saying so lets the next candidate be tried.
    """
    beside = index.value_tokens(match)
    if not spec.block_label:
        return beside
    return tokens_below(page, match.bbox) or beside


def _inline_value_token(match: LabelMatch) -> OcrToken:
    """Wrap a label:value fusion's recovered value fragment as one token.

    There is no token boundary to point ``value_tokens`` at: the value never
    existed as its own OCR detection, it was fused into the label's own last
    token (``docsight.extract.matching._split_fused_label_value``). The fused
    token's own bounding box and confidence are reused as evidence — an
    honest box that contains the value's pixels, even though it is not a
    tight crop around only the digits.
    """
    source = match.tokens[-1]
    value = match.inline_value
    assert value is not None, "caller must check match.inline_value first"
    return OcrToken(
        text=value,
        normalized_text=normalize_text(value),
        confidence=source.confidence,
        bbox=source.bbox,
        page_number=source.page_number,
        script=detect_script(value),
    )


def extract_scalar_field(
    page: OcrPage, index: LabelIndex, spec: FieldSpec
) -> ExtractedField[object]:
    """Resolve one labelled field.

    Candidates are tried best-score-first and the **first that actually parses**
    wins. That ordering is load-bearing: ``Tax`` matches both the totals-block
    label and the line-item column header at score 100, and only one of them has
    a number beside it. Committing to the highest score alone silently picks the
    column header and reports the field as missing.
    """
    candidates = index.candidates(spec.name)
    if not candidates:
        field: ExtractedField[object] = ExtractedField(notes=[f"label for {spec.name} not found"])
        return field

    fallback: ExtractedField[object] | None = None

    for match in candidates:
        tokens = _candidate_tokens(page, index, match, spec)
        extra_notes: list[str] = []
        if not tokens and match.inline_value is not None:
            tokens = [_inline_value_token(match)]
            extra_notes.append(
                f"value recovered from inside the label's own token: {match.inline_value!r}"
            )
        if not tokens:
            continue

        region_text = join_tokens(tokens)
        if spec.kind == "identifier":
            tokens = _pick_identifier(tokens)
        elif spec.kind == "decimal":
            region = _pick_amount(tokens)
            tokens = region.tokens
            if not tokens:
                continue
            if region.rate is not None:
                extra_notes.append(
                    f"read a {region.rate}% rate annotation on this line; "
                    "treated as a rate, not as the amount"
                )

        raw = join_tokens(tokens)
        if spec.kind == "decimal":
            # The narrowing above works on whole tokens; OCR also fuses a
            # misread currency word into the *same* token as the amount, which
            # only a substring choice can undo.
            raw = select_amount_text(raw) or raw
        if raw != region_text:
            # The reviewer must still be able to see what the page actually
            # said, not only the part we decided was the answer.
            extra_notes.append(f"value region read as {region_text!r}")
        normalized, notes = _parse(spec.kind, raw)
        notes = extra_notes + notes
        bbox = BoundingBox.merge([token.bbox for token in tokens])
        # The label score bounds how far the label itself can be trusted; OCR
        # confidence bounds the value. The weaker of the two wins.
        confidence = min(match.score / 100.0, tokens_confidence(tokens))

        if normalized is not None:
            return ExtractedField(
                value=raw,
                normalized_value=normalized,
                confidence=confidence,
                page_number=tokens[0].page_number,
                bbox=bbox,
                extraction_method=ExtractionMethod.LABEL_MATCH,
                notes=notes,
            )

        if fallback is None:
            # Keep the best unparseable attempt so the reviewer still sees what
            # was read and where, rather than an empty field with no evidence.
            fallback = ExtractedField(
                value=raw or None,
                confidence=confidence * 0.5,
                page_number=tokens[0].page_number,
                bbox=bbox,
                extraction_method=ExtractionMethod.LABEL_MATCH,
                notes=notes,
            )

    if fallback is not None:
        return fallback
    return ExtractedField(notes=[f"label for {spec.name} found but no usable value beside it"])


def extract_document_type(page: OcrPage) -> ExtractedField[DocumentType]:
    """Classify from the title, normally the topmost prominent line."""
    best: tuple[float, DocumentType, OcrToken] | None = None

    for line in page.lines[:6]:
        candidate = normalize_for_matching(line.text)
        if not candidate:
            continue
        for type_name, spellings in DOCUMENT_TYPE_LABELS.items():
            score = max(fuzz.partial_ratio(candidate, spelling) for spelling in spellings)
            if score >= 80 and (best is None or score > best[0]):
                best = (score, DocumentType(type_name), line.tokens[0])

    if best is None:
        empty: ExtractedField[DocumentType] = ExtractedField(
            normalized_value=DocumentType.UNKNOWN,
            extraction_method=ExtractionMethod.NONE,
            notes=["no recognisable document title"],
        )
        return empty

    score, document_type, token = best
    return ExtractedField(
        value=document_type.value,
        normalized_value=document_type,
        confidence=score / 100.0,
        page_number=token.page_number,
        bbox=token.bbox,
        extraction_method=ExtractionMethod.LABEL_MATCH,
    )


def extract_currency(page: OcrPage) -> ExtractedField[Currency]:
    """Detect currency from any amount-bearing text.

    An invoice's currency is the currency of its **amounts**, so lines carrying a
    parseable number are considered first. Scanning every line in order instead
    lets a vendor address supply the answer — observed picking up SAR from a
    Riyadh address on a USD invoice.

    Returns absent rather than guessing a default: an unknown currency is an
    extraction failure a reviewer should see, not a value to invent.
    """
    with_amounts = [line for line in page.lines if parse_decimal(line.text) is not None]

    for group in (with_amounts, page.lines):
        for line in group:
            currency = detect_currency(line.text)
            if currency is not None:
                return ExtractedField(
                    value=currency.value,
                    normalized_value=currency,
                    confidence=line.confidence,
                    page_number=line.page_number,
                    bbox=line.bbox,
                    extraction_method=ExtractionMethod.REGEX,
                )
    empty: ExtractedField[Currency] = ExtractedField(
        extraction_method=ExtractionMethod.NONE, notes=["no currency marker found"]
    )
    return empty


def extract_vendor_block(
    page: OcrPage, index: LabelIndex
) -> tuple[ExtractedField[str], ExtractedField[str]]:
    """Vendor name and address, by position rather than by label.

    Explicitly a **heuristic**: vendor blocks are rarely labelled. The rule is
    "the first substantial line below the title, on the page's leading side,
    above the customer block". Recorded as ``SPATIAL`` so the evaluation harness
    can report accuracy by method and expose how much weaker this is than
    label-anchored extraction.

    Restricting to the leading side matters: the vendor block and the invoice
    metadata sit at the same heights on opposite margins and merge into single
    lines, so a whole-line rule returns the vendor name with the invoice number
    glued to it.
    """
    # The BEST-scoring customer label, not the topmost. Candidates include weak
    # matches ("Invoice To" scoring 82 against the title's "Invoice"), and taking
    # the minimum y across all of them collapses the search region to nothing.
    customer_matches = index.candidates("customer_name")
    upper_bound = customer_matches[0].bbox.y0 if customer_matches else page.height * 0.4

    # Which margin the body text starts from, inferred from the widest line.
    rtl = _page_is_rtl(page)

    rows: list[tuple[float, list[OcrToken]]] = []
    for line in page.lines:
        if line.bbox.y0 >= upper_bound:
            continue
        side = [token for token in line.tokens if _on_leading_side(token, page, rtl=rtl)]
        # MIXED counts as textual alongside ARAB/LATN. The document title is a
        # bilingual string ("TAX INVOICE / فاتورة ضريبية") and EasyOCR reads it
        # as a single fused token spanning both scripts on mixed-language pages
        # (docs/... arabic-failure-taxonomy.md, Category 1) - excluding MIXED
        # made that single token invisible to this filter, so the title never
        # qualified as a row and "skip rows[0], the title" silently skipped the
        # vendor name instead.
        textual = [
            token for token in side if token.script in (Script.ARAB, Script.LATN, Script.MIXED)
        ]
        if len(textual) >= 2 or (textual and len(side) == len(textual)):
            rows.append((line.bbox.y0, side))

    # The first such line is the document title.
    body = rows[1:]
    if not body:
        return (
            ExtractedField(notes=["no vendor line found below the title"]),
            ExtractedField(notes=["no vendor address line found"]),
        )

    name = _spatial_field(body[0][1], scale=0.9)
    if len(body) < 2:
        return name, ExtractedField(notes=["no vendor address line found"])
    return name, _spatial_field(body[1][1], scale=0.8)


def _page_is_rtl(page: OcrPage) -> bool:
    arabic = sum(1 for token in page.tokens if token.script == Script.ARAB)
    latin = sum(1 for token in page.tokens if token.script == Script.LATN)
    return arabic > latin


def _on_leading_side(token: OcrToken, page: OcrPage, *, rtl: bool) -> bool:
    midpoint = page.width / 2
    return token.bbox.center_x > midpoint if rtl else token.bbox.center_x < midpoint


def _spatial_field(tokens: list[OcrToken], *, scale: float) -> ExtractedField[str]:
    if not tokens:
        return ExtractedField(notes=["no tokens for this block"])
    text = join_tokens(tokens)
    return ExtractedField(
        value=text,
        normalized_value=text,
        confidence=tokens_confidence(tokens) * scale,  # positional guess, not a label match
        page_number=tokens[0].page_number,
        bbox=BoundingBox.merge([token.bbox for token in tokens]),
        extraction_method=ExtractionMethod.SPATIAL,
    )
