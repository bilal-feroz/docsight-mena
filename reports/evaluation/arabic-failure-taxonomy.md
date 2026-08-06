# Arabic and mixed-language failure taxonomy — `eval-corpus-v2`, EasyOCR

Built from `reports/evaluation/failures.json` (453 field mismatches, corpus
`eval-corpus-v2`, renderer `harfbuzz-glyphs-v1`) plus direct inspection of the
real EasyOCR tokens, `LabelIndex` candidates and extracted values for
representative documents, via the production pipeline
(`docsight.pipeline.run_pipeline`) — not simulated.

**Nothing here is implemented yet.** This is the analysis phase.

## How to read this

Each category states: which documents and fields it explains, a representative
OCR line verbatim, the pipeline stage responsible, a proposed fix (if one is
safe), and the regression risk of that fix. Categories are ordered by how many
field instances they explain, since that is the leverage that matters for
Phase 2.

## Category 1 — Bilingual label fused into one OCR token

**Explains:** `customer_name`, `vendor_name`, `vendor_address`,
`payment_terms` on **12/12 mixed documents** — 48 field instances, all at
confidence 0.00 or contaminated. This is the single largest category.

**Mechanism.** The generator draws the customer-block label as one bilingual
string, `"Bill To / فاتورة إلى"`. On every mixed document, EasyOCR returns this
as **one token**, not the several tokens the label matcher assumes:

```
eval-mixed-000, line 5: 'Bill To فاتورة إلى'   (ONE token, confirmed via
                                                 page.lines[5].tokens)
```

`LabelIndex._matches_in_line` builds window texts from token *counts*, up to
`MAX_LABEL_TOKENS`. A single fused token can only ever be tested as a
size-1 window, and `fuzz.ratio("bill to فاتوره الي", "bill to")` scores far
below the 78 threshold because the candidate string is now nearly three times
longer than the spelling. Measured: this match is `None`.

With the real label unmatched, `customer_name`'s only surviving candidate is a
**false positive** on a completely different line: the bare word `"الفاتورة"`
("the invoice", the Arabic half of the *Invoice No.* bilingual label)
fuzzy-matches the customer_name dictionary entry `"فاتورة إلى"` at score 90.0
(shared root). Consequences cascade:

1. `customer_name` resolves via `tokens_below` on *that* line, grabbing the
   entire next line — the vendor address plus the Issue Date label and value —
   as one contaminated string.
2. `extract_vendor_block`'s `upper_bound` is derived from
   `customer_matches[0].bbox.y0`, which is now this false match's box, near
   the top of the page. Every candidate row for the spatial vendor-name/address
   scan sits at or below that y, so `rows` ends up empty and both fields
   resolve to `None`.

Representative:

| Doc | Field | Expected | Predicted |
|---|---|---|---|
| eval-mixed-000 | `customer_name` | `القابضة الكثبان الفضية` | `شارع الشيخ زايد  أبوظبى Issue Date تارخ الإصدار : 24\|\|02\|2026` |
| eval-mixed-000..011 | `vendor_name` | e.g. `النور للتجارة ذ.م.م` | `None` (conf 0.00) |
| eval-mixed-000..011 | `vendor_address` | e.g. `شارع الشيخ زايد، أبوظبي` | `None` (conf 0.00) |
| eval-mixed-000..011 | `payment_terms` | e.g. `صافي 30 يوم` | `None` (conf 0.00) |

**Stage:** `docsight/extract/matching.py` — `_matches_in_line` / `_window_text`.

**Proposed fix.** When a single token mixes Arabic-block and Latin-block
*letters* (not just digits — digits are script-neutral and appear in every
identifier), it can only be the product of an OCR detector fusing two adjacent
different-script words: a normal Arabic word contains no Latin letters and vice
versa. For such a token, in addition to testing the whole normalized text,
split it at each script-transition boundary and test each piece against the
spellings too, taking the best score. Purely mechanical (regex on Unicode
block boundaries), touches nothing else about scoring, and cannot fire on any
ordinary single-script token or on identifiers (Latin letters + digits, no
Arabic).

**Regression risk:** low. Only activates for tokens containing both an Arabic
letter and a Latin letter, which — outside this exact fused-bilingual-label
scenario — essentially never occurs in this corpus. Existing single-script
matches are untouched.

## Category 2 — Label glued to its own trailing value

**Explains:** `due_date` on **12/12 Arabic-only documents** — 12 field
instances, all with a completely wrong value (not a formatting difference: the
predicted date is a different date, matching `issue_date`'s value).

**Mechanism.** `due_date`'s Arabic label and its value are drawn adjacently
with no wide gap. EasyOCR fuses the distinguishing second word of the label
with the colon and the date digits into one token:

```
eval-ar-000, line 3 tokens:
  [3] 'تاريخ'
  [4] 'الاستحقاق : 2026|04|13'      <- label tail + value, ONE token
```

The best 2-token window `"تاريخ الاستحقاق : 2026|04|13"` normalizes to
`'تاريخ الاستحقاق 2026 04 13'` (27 chars) against the spelling `'تاريخ
الاستحقاق'` (16 chars): `fuzz.ratio` = 73.2, **just under** the 78 threshold.
Verified directly. So `due_date`'s own real label is never registered.

Its only candidate is then a cross-field false positive: `issue_date`'s own
label `"تاريخ الإصدار"` fuzzy-matches `due_date`'s spelling list at score 80.0
(shared `"تاريخ ال..."` prefix), and its value region resolves to
*issue_date's own value*.

| Doc | Field | Expected | Predicted |
|---|---|---|---|
| eval-ar-000 | `due_date` | `2026-04-13` | `2026-02-27` (= issue_date) |
| eval-ar-001 | `due_date` | `2026-12-15` | `2026-10-16` (= issue_date) |
| eval-ar-002..011 | `due_date` | (own date) | (issue_date's value, same pattern) |

**Stage:** `docsight/extract/matching.py` — same window-matching stage as
Category 1, different fusion shape (label+value, not label+label).

**Proposed fix.** Narrower and safer than it looks, because it is anchored on
a character that never appears in this domain's identifiers: a colon.
When a token's text matches `^(label)\s*:\s*(value)$` where `value` is
composed only of digit/separator characters (`[\d/|.\-]+`), test `label` (or
the window ending in this token with its tail stripped) against the field's
spellings on its own. If that reaches threshold, register the match with the
stripped `value` fragment carried alongside it (a new `inline_value: str |
None` on `LabelMatch`) rather than as a token span — there is no token
boundary to point `value_tokens` at, since the value never existed as a
separate token. `extract_scalar_field` falls back to wrapping `inline_value` in
a single synthetic `OcrToken` (reusing the fused token's own bounding box and
confidence — an honest evidence box, not a fabricated sub-region) only when the
normal token-based value region is empty. Everything downstream (`_parse`,
`_pick_amount`, notes) is unchanged.

**Regression risk:** medium-low. Larger surface than Category 1 (new field on
`LabelMatch`, a new fallback path in `extract_scalar_field`), but self-gated
twice — the colon anchor cannot match a dash-separated identifier, and the
label-part must still independently clear the fuzzy threshold — so it cannot
manufacture a match where none is otherwise justified. Needs the widest test
coverage of the three selected fixes.

## Category 3 — Identifier leading-character OCR confusion

**Explains:** `invoice_number` on **12/12 Arabic + 12/12 mixed + at least 2
English** documents (26+ instances), and `purchase_order_number` wherever OCR
already produced a value (4/12 Arabic, several mixed/English) — this category
does not touch the documents where the label was never found at all
(Category 5).

**Mechanism.** EasyOCR consistently reads the capital letter **I** as **[** at
the start of `INV-...`, and the letter **O** as digit **0** in `PO-...`,
independent of language:

```
ar:     [NV-2026-296984   (expected INV-2026-296984)   x12/12
mixed:  [NV-2026-681900   (expected INV-2026-681900)   x12/12
en:     [NV-2026-050049   (expected INV-2026-050049)
ar:     P0-2026-0154      (expected PO-2026-0154)
mixed:  P0-2026-1433      (expected PO-2026-1433)
en:     P0-2026-5243      (expected PO-2026-5243)
```

Confidence on these is already high (0.67–0.99) — the field is *found*, only
one leading character is wrong, and this is the difference between 0% and a
correct field for every one of these documents.

**Stage:** `docsight/extract/fields.py` — `_pick_identifier` / `_parse` for
`kind="identifier"`.

**Proposed fix.** Scoped strictly to the alphabetic prefix of an identifier
value (the run of letters before the first digit), never to the digit/serial
portion: apply a small, symmetric, well-documented confusion table (`[` → `I`,
`0` → `O` when a digit sits among letters rather than in a digit run) only when
deriving `normalized_value`, leaving `value` (raw OCR text) untouched for
audit. This is the identifier-domain equivalent of `fold_digits` /
`fold_numeric_punctuation` already in `docsight/text/normalize.py` — a
conservative, lossless-on-the-original-text correction, not a guess.

**Regression risk:** low. Confined to `kind="identifier"` parsing, never
touches amounts, dates or free text. Improves English too (no language
branch), so "does not harm English" is automatic rather than something to
verify separately.

## Category 4 — Arabic short-word root-similarity false matches

**Explains:** `vat_amount` on 12/12 mixed documents (paired with Category 5),
`subtotal` contamination on mixed documents where the payment-terms line wins
by default, and is a **contributing** cause to Category 2's due_date/issue_date
collision (the `"تاريخ الإصدار"` vs `due_date`'s spellings match at 80 is this
same phenomenon, not just token fusion).

**Mechanism.** Short Arabic financial/legal terms sharing a root fuzzy-match
each other's dictionary entries at scores that clear the 78 threshold, because
`fuzz.ratio` on short strings swings by 15–25 points per character difference:

```
"الضريبي" (of-tax, TRN's own adjective)  vs  "الضريبة" (VAT spelling)  -> 85.7
"صافي"    (bare "net", in payment terms)  vs  "الصافي" (subtotal spelling) -> 80.0
"تاريخ الإصدار" (issue date's own label) vs  due_date's spellings        -> 80.0
```

Representative: `vat_amount` on every mixed document resolves via `"الضريبي"`
(TRN's own label) at score 85.7, whose value region happens to contain the TRN
digit string — which is why `vat_amount` and `due_date` predict the *identical*
15-digit number on the same document (see Category 5).

**Stage:** `docsight/extract/labels.py` (dictionary) and
`docsight/extract/matching.py` (scoring), jointly.

**Not selected for this pass.** A length-aware threshold (higher bar for short
spellings) would suppress all three collisions shown above with one general
mechanism, but a blanket or naive version risks silently raising the bar on
the *intentional* fuzzy tolerance this matcher exists for (`VAT` → `VA7`,
`Bill To` → `Bil\| To`, documented in `matching.py`'s own module docstring) —
verifying it does not regress those requires empirically checking ratios for
every already-relied-upon fuzzy case in the test suite, which is more
validation than fits in this pass alongside the three selected fixes.
**Recommended as the next investigation**, not attempted here.

## Category 5 — Two side-by-side bilingual blocks with overlapping geometry

**Explains:** `due_date` and `vat_amount` on 12/12 mixed documents predicting
the *identical* wrong value (the vendor's 15-digit TRN number).

**Mechanism.** `vendor_tax_registration_number` (anchored at the content-right
margin) and `due_date` (anchored at the left margin) are drawn on the same
row, opposite sides — the layout `matching.py`'s own docstring already
describes as a known hazard ("the vendor's TRN sits at the same height as the
Due Date"). On mixed documents the TRN's 15-digit value is wide enough that its
rendered box extends further left than "Due Date"'s own Arabic label half, so
the two blocks' token x-positions **interleave**:

```
eval-mixed-000, line 3:
  TRN  الرق  الضريبي  Due  Date  [509130556560161]  تاريخ  الاستحقاق  :  [04/2026|10]
       (TRN label)              (TRN's OWN value)   (Due Date's own Arabic half)
```

`due_date`'s "Due Date"(EN) match absorbs the TRN's value token before reaching
its own Arabic continuation, and the block-gap cut then fires *before*
`"تاريخ"` — because that position is a registered label start (Category 4's
false match) — stopping the value region at just the interloping TRN digits.
`_absorb_translated_label` cannot see past a genuinely foreign token (the TRN
value) sitting between a label's two bilingual halves; it was written assuming
at most a single separator token between them.

**Stage:** `docsight/extract/matching.py` — `_absorb_translated_label` and
`LabelIndex.value_tokens`'s block-gap cut, jointly, against a layout geometry
neither was designed for.

**Not selected for this pass.** This requires the absorption/cut logic to
distinguish "a genuinely foreign token sits between this label's two halves"
from "this label has no continuation," which needs real redesign (e.g.
tolerating exactly one non-matching, non-separator token before giving up, or
reasoning about column membership rather than pure left-to-right order) and
correspondingly wider test coverage than fits alongside the three selected
fixes without raising real regression risk elsewhere in bilingual value
resolution. Documented for a dedicated follow-up.

## Category 6 — Currency false-positive from a known garbled substring

**Explains:** `currency` on 5/12 Arabic + 3/12 mixed documents, always
`SAR` misread as `USD`.

**Mechanism.** EasyOCR reads `"SAR"` as `"$4R"` (the same misread S12b already
handles for *amount* parsing). `detect_currency`'s USD marker list includes the
bare symbol `"$"`, matched by substring containment (no word boundary, since
`"$"` is not alphabetic): `"$4R 166,009.50"` contains `"$"` and is detected as
USD before any SAR marker is checked.

**Stage:** `docsight/text/numbers.py` — `detect_currency`.

**Not selected for this pass.** A regex requiring `$` to be immediately
followed by a digit would not discriminate this case: `"$4R"` already has `$`
directly against a digit (`4`), which is indistinguishable by that rule alone
from a genuine `"$4"` amount. A safe fix needs a different signal (e.g.,
checking whether the same line also carries an unambiguous SAR/AED marker
elsewhere, or requiring the digit run after `$` to be followed by a plausible
amount rather than a stray letter) that has not been designed or verified here.
8 field instances; smaller payoff than the three selected fixes and not yet a
safe rule.

## Category 7 — Line-item row/column misassignment

**Explains:** the bulk of `line_items.quantity` (21 ar + 19 mixed), a share of
`line_items.description`, `.total`, `.tax` mismatches.

**Mechanism, mixed:** overwhelmingly `expected=<N>, predicted=None` — the
quantity cell was never recovered at all (63/91 `line_items.quantity`
mismatches project-wide are `predicted=None`). Consistent with Arabic table
rows wrapping or losing a column during reading-order assembly under a CER of
12.9–18.8% on these pages.

**Mechanism, Arabic description:** `eval-ar-002`'s row descriptions are
**shifted by one row** (`رسوم النقل` expected, `أثاث` — a different row's
text — predicted; `الطباعة والقرطاسية` expected, `ترخيص برمجيات` — again
another row — predicted). This is a row-alignment defect in table
reconstruction under noisy OCR, not a labelling issue.

**Stage:** `docsight/extract/line_items.py` (table reconstruction) combined
with raw OCR line/word drops in the table region.

**Not selected for this pass.** Table reconstruction under this error rate is
a substantially different, larger problem than scalar-field label matching,
and the row-shift failure mode in particular has no narrow, safe fix — it
would require re-deriving row identity independent of read order, which is a
project of its own. Documented, not attempted.

## Category 8 — Genuine, unrecoverable OCR character errors

**Explains:** the remainder — `vendor_address` comma/hamza/semicolon
confusion (`،` → `ء`/`؛`/dropped) on most Arabic documents, isolated dropped
letters in `customer_name` (`الكثبان` → `الكثبا`, `الميناء` → `المينا`),
`line_items.description` truncation and letter substitution
(`صيانة السنوية` → `الصيانة السنوب ية`), diacritic noise in `vendor_name`.

**Stage:** OCR recognition itself.

**Not selected — explicitly out of scope.** These are recognition errors with
no safe, general normalization: correcting them would mean guessing intended
text from a corrupted reading, which is precisely what the task instructions
rule out ("do not try to solve genuine OCR character errors inside extraction
logic unless a safe normalization rule exists"). No such rule exists for these.

## Summary — leverage vs. risk

| Category | Field instances | Risk | Selected |
|---|---:|---|---|
| 1. Bilingual label fusion | 48 | low | **yes** |
| 3. Identifier leading-char confusion | 26+ | low | **yes** |
| 2. Label:value fusion | 12 | medium-low | **yes** |
| 4. Arabic root-similarity collisions | ~30 | medium (untested threshold change) | no — next investigation |
| 5. Interleaved bilingual blocks | 24 | high (needs absorption redesign) | no — follow-up |
| 6. Currency `$` false positive | 8 | medium (no safe rule yet) | no |
| 7. Line-item misalignment | 60+ | high (table reconstruction) | no |
| 8. Genuine OCR character errors | remainder | n/a — no safe fix exists | no |
