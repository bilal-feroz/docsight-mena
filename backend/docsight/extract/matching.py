"""Locate labels on a page and the values that belong to them.

Matching is **fuzzy by necessity**, not by preference. Measured on this stack,
EasyOCR reads `VAT` as `VA7` or `٧٥T`, `Bill To` as `Bil| To`, and Arabic labels
lose characters wholesale (`رقم` → `;اقم`). Exact dictionary lookup finds almost
nothing on a real scan.

Value resolution exploits an invariant established upstream: lines are stored in
**logical reading order** (``docsight.text.reading_order``), so a labelled
field's value is simply the tokens *after* its label — identically for RTL and
LTR, with no direction-specific branch.

Two things make that naive rule wrong on a real invoice, and :class:`LabelIndex`
exists to fix both:

* **Two fields can share one visual line.** On an A4 invoice the vendor's TRN sits
  at the same height as the Due Date. Line grouping correctly merges them, so
  "everything after the TRN label" swallows ``Due Date: 28/03/2026``. Values are
  therefore cut at the next label *anywhere* on the line.
* **The same word labels different things.** ``Tax`` is both a totals-block label
  and a line-item column header, and both score 100. Resolution must be able to
  try candidates in order rather than committing to the first perfect score.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from docsight.extract.labels import FIELD_LABELS, MAX_LABEL_TOKENS
from docsight.schemas.enums import Script
from docsight.schemas.geometry import BoundingBox
from docsight.schemas.ocr import OcrLine, OcrPage, OcrToken
from docsight.text import detect_script, is_amount_token, normalize_for_matching, split_by_script

# Below this, a "match" is noise. Tuned against the observed OCR error rate:
# high enough to reject unrelated text, low enough to survive VAT -> VA7.
DEFAULT_LABEL_THRESHOLD = 78.0

# A later label only ends the current value when it starts a visually separate
# block. Expressed as a multiple of text height so it scales with render DPI.
_BLOCK_GAP_RATIO = 2.5


@dataclass(frozen=True)
class LabelMatch:
    """A label found on a page."""

    field_name: str
    line_index: int
    line: OcrLine
    start: int
    """Index of the first label token within the line."""
    end: int
    """Index one past the last label token."""
    score: float
    """Fuzzy similarity, 0-100."""
    matched_text: str
    inline_value: str | None = None
    """A value fragment recovered from *inside* the label's own last token.

    Set only when the label's tail was fused with its value into one OCR
    detection (``"الاستحقاق : 2026|04|13"``, see :func:`_split_fused_label_value`)
    - there, no separate value token exists at all, so there is nothing for
    :meth:`LabelIndex.value_tokens` to point at. Consumed by
    ``docsight.extract.fields.extract_scalar_field`` only when the normal
    token-based value region comes back empty.
    """

    @property
    def tokens(self) -> list[OcrToken]:
        return self.line.tokens[self.start : self.end]

    @property
    def bbox(self) -> BoundingBox:
        return BoundingBox.merge([token.bbox for token in self.tokens])


def _window_text(line: OcrLine, start: int, size: int) -> str:
    tokens = line.tokens[start : start + size]
    return normalize_for_matching(" ".join(token.text for token in tokens))


def _raw_window_text(line: OcrLine, start: int, size: int) -> str:
    tokens = line.tokens[start : start + size]
    return " ".join(token.text for token in tokens)


# Anchored on a colon deliberately: no identifier in this domain (INV-, PO-,
# a bare-digit TRN) ever contains one, so this can never misfire on a genuine
# identifier however it strips. The value side is restricted to digits and
# date/number separators - never letters - so it can only capture something
# that is plausibly a date or amount fragment, not an arbitrary word.
_FUSED_LABEL_VALUE_RE = re.compile(r"^(?P<label>.+?)\s*:\s*(?P<value>[\d/|.\-]+)$")


def _split_fused_label_value(text: str) -> tuple[str, str] | None:
    """Split ``"label : value"`` when a token fuses a label's tail with its
    own value.

    Measured: EasyOCR reads ``due_date``'s Arabic continuation and its value
    as one token, ``"الاستحقاق : 2026|04|13"``. Whole-string ratio against the
    spelling ``"تاريخ الاستحقاق"`` scores 73.2 — just under the 78 threshold —
    because the candidate string is padded with a value the spelling knows
    nothing about. Stripping the value back off recovers the real 100-point
    match. Returns ``None`` when there is nothing colon-separated to strip, or
    either side is empty; the caller still requires the label side to
    independently clear the fuzzy threshold, so finding a colon here is
    necessary but never sufficient for a match.
    """
    match = _FUSED_LABEL_VALUE_RE.match(text.strip())
    if match is None:
        return None
    label_part = match.group("label").strip()
    value_part = match.group("value").strip()
    if not label_part or not value_part:
        return None
    return label_part, value_part


def _window_score(
    line: OcrLine, start: int, size: int, spellings: tuple[str, ...]
) -> tuple[float, str | None]:
    """Best fuzzy ratio for one window, plus an inline value if recovered.

    Two independent fallbacks. Neither changes how an ordinary window scores;
    both only ever *add* candidate text alongside the normal whole-window
    comparison.

    **Script-split**, scoped to **single-token windows only** (``size == 1``).
    A single token whose raw text mixes Arabic and Latin *letters* (digits are
    script-neutral, so an identifier like ``INV-2026`` never triggers this)
    can only be the product of an OCR detector fusing two adjacent
    different-script words into one detection — no real word in this domain
    mixes scripts. Measured: EasyOCR returns the bilingual label ``"Bill To /
    فاتورة إلى"`` as a single token on every mixed document, and the merged
    text is too long relative to either half's spelling to ever clear the
    threshold as a whole.

    Multi-token windows must **not** get the script-split treatment. A window
    spanning several genuinely separate tokens (say, ``"Subtotal المجموع
    الفرعي AED 164,343.50"``) also "mixes scripts" in aggregate, and splitting
    it would let a high-scoring internal part (``"المجموع الفرعي"`` against the
    ``subtotal`` spelling) credit the *entire* window as matched — silently
    absorbing the amount into the label span. Ordinary multi-token windows
    already find the correct boundary through the normal ``start``/``size``
    search.

    **Label:value fusion**, scoped to the window's own **last token**,
    whatever the window size — see :func:`_split_fused_label_value`. Unlike
    the script-split fallback this legitimately applies within a multi-token
    window, because the fusion happens at the *end* of the label, not
    necessarily at its start: ``"تاريخ"`` (a separate, clean token) plus
    ``"الاستحقاق : 2026|04|13"`` (the fused tail) is exactly the two-token
    window this recovers.
    """
    candidate = _window_text(line, start, size)
    best_score = max((fuzz.ratio(candidate, spelling) for spelling in spellings), default=0.0)

    if size == 1:
        raw = _raw_window_text(line, start, size)
        if detect_script(raw) == Script.MIXED:
            for part in split_by_script(raw):
                normalized = normalize_for_matching(part)
                if normalized:
                    best_score = max(
                        best_score, max(fuzz.ratio(normalized, spelling) for spelling in spellings)
                    )

    inline_value: str | None = None
    split = _split_fused_label_value(line.tokens[start + size - 1].text)
    if split is not None:
        label_part, value_part = split
        prefix_raw = _raw_window_text(line, start, size - 1) if size > 1 else ""
        stripped = normalize_for_matching(f"{prefix_raw} {label_part}".strip())
        if stripped:
            score = max(fuzz.ratio(stripped, spelling) for spelling in spellings)
            if score > best_score:
                best_score = score
                inline_value = value_part

    return best_score, inline_value


def _matches_in_line(
    line: OcrLine,
    line_index: int,
    field_name: str,
    spellings: tuple[str, ...],
    threshold: float,
) -> LabelMatch | None:
    """Best label occurrence within one line.

    Ties are broken toward the **longer** window so that ``Invoice No.`` wins
    over a bare ``Invoice``; otherwise the leftover ``No.`` leaks into the value.
    """
    best: LabelMatch | None = None
    for start in range(len(line.tokens)):
        for size in range(1, min(MAX_LABEL_TOKENS, len(line.tokens) - start) + 1):
            candidate = _window_text(line, start, size)
            if not candidate:
                continue
            score, inline_value = _window_score(line, start, size, spellings)
            if score < threshold:
                continue
            better = best is None or (score, size) > (best.score, best.end - best.start)
            if better:
                best = LabelMatch(
                    field_name=field_name,
                    line_index=line_index,
                    line=line,
                    start=start,
                    end=start + size,
                    score=score,
                    matched_text=candidate,
                    inline_value=inline_value,
                )

    if best is None:
        return None
    return _absorb_translated_label(best, line, spellings, threshold)


def _absorb_translated_label(
    match: LabelMatch, line: OcrLine, spellings: tuple[str, ...], threshold: float
) -> LabelMatch:
    """Extend a match over the other half of a bilingual label.

    Gulf invoices routinely print ``Invoice No. / رقم الفاتورة:`` as one label.
    No single dictionary spelling matches that concatenation, so the window
    matcher finds only the English half and the Arabic half leaks into the value.

    Both halves are the *same field's* label, so after an initial match the
    following tokens are re-tested against the same spellings (skipping a
    separator such as ``/``) and absorbed when they also match.

    Absorption stops at a **monetary token**, never crossing it. Reading order
    can interleave an amount into the middle of a bilingual label — measured on
    the zero-rate mixed layout, the line assembles as
    ``VAT / ضريبة القيمة 0.00 المضافة USD`` — and without this guard the label
    grows over ``0.00``, leaving ``USD`` as the value region and the VAT amount
    unfindable. A label half is words; an amount is the answer, and swallowing
    the answer into the question cannot be recovered downstream.
    """
    end = match.end
    inline_value = match.inline_value
    while end < len(line.tokens):
        offset = 1 if _is_separator(line.tokens[end].text) else 0
        # Maximise (score, size), the same tie-break the main matcher uses.
        # Taking the first match absorbs only "تاريخ" and leaves "الإصدار:" in
        # the value; taking the longest absorbs "صافي" out of the payment term.
        # Best score first, longer window only as a tie-break, is correct for
        # both.
        best: tuple[float, int] = (0.0, 0)
        best_inline_value: str | None = None
        for size in range(1, min(MAX_LABEL_TOKENS, len(line.tokens) - end - offset) + 1):
            if is_amount_token(line.tokens[end + offset + size - 1].text):
                break
            candidate = _window_text(line, end + offset, size)
            if not candidate:
                continue
            score, window_inline_value = _window_score(line, end + offset, size, spellings)
            if score >= threshold and (score, size) > best:
                best = (score, size)
                best_inline_value = window_inline_value
        if best[1] == 0:
            break
        end = end + offset + best[1]
        # A later absorbed segment's inline value supersedes an earlier one:
        # the field's real value sits at the end of its label, not the start.
        if best_inline_value is not None:
            inline_value = best_inline_value

    if end == match.end:
        return match
    return LabelMatch(
        field_name=match.field_name,
        line_index=match.line_index,
        line=line,
        start=match.start,
        end=end,
        score=match.score,
        matched_text=_window_text(line, match.start, end - match.start),
        inline_value=inline_value,
    )


def _is_separator(text: str) -> bool:
    return text.strip() in {"/", "|", "-", "–", "—", ":", "،", "\\"}


@dataclass
class LabelIndex:
    """All label occurrences on a page, and the value regions they bound."""

    page: OcrPage
    matches: dict[str, list[LabelMatch]] = field(default_factory=dict)
    _starts: dict[int, set[int]] = field(default_factory=dict)

    @classmethod
    def build(cls, page: OcrPage, *, threshold: float = DEFAULT_LABEL_THRESHOLD) -> LabelIndex:
        index = cls(page=page)
        for field_name, spellings in FIELD_LABELS.items():
            found: list[LabelMatch] = []
            for line_index, line in enumerate(page.lines):
                match = _matches_in_line(line, line_index, field_name, spellings, threshold)
                if match is not None:
                    found.append(match)
                    index._starts.setdefault(line_index, set()).add(match.start)
            index.matches[field_name] = sorted(found, key=lambda m: m.score, reverse=True)
        return index

    def candidates(self, field_name: str) -> list[LabelMatch]:
        """Label occurrences for a field, best score first."""
        return self.matches.get(field_name, [])

    def value_tokens(self, match: LabelMatch) -> list[OcrToken]:
        """Tokens after the label, up to where the next field's block begins.

        The cut keeps ``TRN: 386379402654235`` from absorbing the
        ``Due Date: 28/03/2026`` that shares its visual line.

        A later label start alone is **not** enough to cut, because value text
        legitimately collides with label vocabulary: the payment term
        ``Due on receipt`` matches the ``Due On`` spelling at full score, and
        cutting there would discard the answer. A separate *block* is therefore
        required — a label start preceded by a horizontal gap several times the
        text height. Two fields sharing a line are separated by hundreds of
        pixels; a label and its own value by a dozen.
        """
        tokens = match.line.tokens
        starts = self._starts.get(match.line_index, set())

        for position in range(match.end + 1, len(tokens)):
            if position not in starts:
                continue
            previous, current = tokens[position - 1], tokens[position]
            # Separation between the two boxes, direction-agnostic. Subtracting
            # x0 - x1 assumes left-to-right adjacency and goes negative on an
            # RTL line, so the cut never fires and the TRN swallows the Due Date.
            gap = max(previous.bbox.x0, current.bbox.x0) - min(previous.bbox.x1, current.bbox.x1)
            threshold = _BLOCK_GAP_RATIO * max(previous.bbox.height, 1.0)
            if gap > threshold:
                return tokens[match.end : position]

        return tokens[match.end :]


def tokens_below(
    page: OcrPage, anchor: BoundingBox, *, max_gap: float = 90.0, min_overlap: float = 0.25
) -> list[OcrToken]:
    """Tokens on the next line down that sit under ``anchor`` horizontally.

    The fallback for block labels — ``Bill To:`` sits above the customer name
    rather than beside it, as do vendor address blocks.
    """
    candidates: list[tuple[float, list[OcrToken]]] = []

    for line in page.lines:
        line_box = line.bbox
        gap = line_box.y0 - anchor.y1
        if gap < 0 or gap > max_gap:
            continue
        if line_box.horizontal_overlap_ratio(anchor) < min_overlap:
            continue
        candidates.append((gap, line.tokens))

    if not candidates:
        return []
    return min(candidates, key=lambda item: item[0])[1]


def join_tokens(tokens: list[OcrToken]) -> str:
    """Join tokens into text, preserving their logical order."""
    return " ".join(token.text for token in tokens).strip()


def tokens_confidence(tokens: list[OcrToken]) -> float:
    """Minimum confidence across tokens.

    Minimum, not mean: a value is only as trustworthy as its worst-read token,
    and one mangled digit ruins an amount however clean the rest of the line was.
    """
    if not tokens:
        return 0.0
    return min(token.confidence for token in tokens)
