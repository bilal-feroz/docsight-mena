# Data Strategy

## Conclusion first

**There is no public dataset of Arabic invoices with invoice-level field
annotations and bounding boxes.** I looked; the candidates that sound like they
qualify do not. The closest real asset is CORU/ReceiptSense — Arabic-English
*receipts*, MIT-licensed, with boxes — which is genuinely useful but is not
invoices and lacks TRN, PO number, VAT breakdown, due date and payment terms.

Therefore: a synthetic bilingual invoice generator is not a convenience for
v0.1, it is the only way to get field-level Arabic ground truth at all. CORU is
adopted as a *real-world OCR and generalization check*, not as the primary
training or field-extraction set.

## Datasets investigated

Each verified against its dataset card, paper or licence page — not assumed from
the name.

### Adopted

**CORU / ReceiptSense** — `abdoelsayed/CORU` (HF), arXiv 2406.04493

| Attribute | Finding |
|---|---|
| Languages | Arabic 53.6%, English 26.2%, **mixed 20.3%** |
| Documents | Retail receipts (supermarkets, restaurants, clothing) |
| Size | 20,000 annotated receipts; 30,000 OCR-annotated images; 10,000 item-level |
| Annotations | merchant name, date, receipt number, items, totals, prices |
| Bounding boxes | **Yes** — YOLO/COCO detection format |
| Format | YOLO/COCO + character-level OCR + CSV for IE + JSON QA |
| Licence | **MIT** |
| Restrictions | None beyond MIT |
| Download | Public on HF and GitHub |

Why it matters: it is the only substantial public Arabic-English document
dataset I found with real photographs, real degradation and real boxes. It
covers the *mixed-language* case explicitly, which is the hardest case and the
one our synthetic generator is most likely to make too easy.

Why it is not sufficient: receipts ≠ tax invoices. No TRN, no PO number, no
VAT-line breakdown, no due date, no payment terms, no vendor address block. Its
field set overlaps ours on roughly `vendor_name`, `invoice_number`, `issue_date`,
`total_amount` and line items only.

**Planned use in v0.1:** none beyond documenting it. **v0.2:** use the ~5 overlapping
fields as an out-of-distribution generalization check, reported separately and
never mixed into synthetic numbers.

### Rejected, with reasons

**XFUND** — rejected. Widely cited as "the multilingual form dataset", and it is
the single most common mistake in projects like this. Verified: it covers
**seven languages — Chinese, Japanese, Spanish, French, Italian, German,
Portuguese**. **Arabic is not among them.** 1,393 forms total (~149 train / 50
test per language). Useless for this project.

**AMuRD** — rejected despite being Arabic-English receipts. Verified: 47,720
samples, but it is **text-only, item-level records** — item names, classes,
prices, brands, weights. No page images with spatial coordinates. Licence not
explicitly stated in the paper. It cannot support any spatial or evidence-linking
task, which is the core of this project.

**FUNSD** — rejected. English only, 199 forms, and the licence restricts use to
"non-commercial, research and educational purposes" with no redistribution
rights. Cannot ship in an MIT portfolio repo.

**CORD** — considered, not adopted. Indonesian receipts, CC BY 4.0, has boxes and
multi-level parsing labels. Permissive and well-built, but zero Arabic and a
different field ontology. Would add noise without addressing the actual gap.

**SROIE (ICDAR 2019 Task 3)** — considered, not adopted. English receipts,
4 fields (company, date, address, total). Distributed via the RRC competition
portal, which requires registration and whose terms are competition-scoped
rather than a clean open licence. Small field set, no Arabic, licence friction.

**LayoutLM-era generic invoice sets on HF** (`longmaodata/Invoice-annotation`,
`Voxel51/high-quality-invoice-images-for-ocr`, various `*-donut-data` sets) —
rejected as a class. They are English, provenance is usually unstated, and
several are themselves synthetic without documented generation. Using one would
mean inheriting an unknown licence for an unknown distribution.

### Not used, noted

**DocLayNet** (CDLA-Permissive) and **PubLayNet** are layout-segmentation
datasets — page regions, not invoice fields, and no Arabic. Relevant only if we
later add a document-layout-detection stage.

## Synthetic generator

### Why synthetic is the correct primary source here

1. It is the only way to get exact bounding-box ground truth for *every* field
   including ones no public Arabic dataset annotates (TRN, PO, VAT breakdown).
2. It gives controlled per-language splits — Arabic-only, English-only, mixed —
   so metrics can be reported per language rather than as one blended number.
3. Degradations are parameterized, so we can measure *which* degradation breaks
   extraction rather than observing that "accuracy is low".

### The honesty problem with synthetic data

A synthetic-only evaluation measures how well the system reads its own
renderer. This is the single biggest integrity risk in the project and the
evaluation report must state it on every page. Mitigations:

- Font, layout template, colour, spacing and degradation are all randomized, and
  the **evaluation split uses fonts and templates held out from development**.
- Every OCR metric in the report is labelled "on synthetic corpus vN".
- CORU provides the real-world check in v0.2. Until that runs, generalization is
  reported as `not_yet_measured`.

### Fonts — licensing

The host has Arial, Tahoma, Times New Roman and Segoe UI, all Arabic-capable and
all **proprietary Monotype/Microsoft fonts that cannot be redistributed** or
baked into a Docker image. They are usable for local probing only.

The generator uses SIL Open Font License 1.1 fonts, fetched by a setup script
and gitignored, never committed:

| Font | Script | Licence | Role |
|---|---|---|---|
| Noto Naskh Arabic | Arabic | OFL 1.1 | primary Arabic body |
| Amiri | Arabic | OFL 1.1 | traditional Naskh variant |
| Scheherazade New | Arabic | OFL 1.1 | held out for eval split |
| IBM Plex Sans Arabic | Arabic | OFL 1.1 | modern sans variant |
| Noto Sans / DejaVu Sans | Latin | OFL 1.1 / free | Latin body |

OFL permits redistribution and commercial use provided the font is not sold on
its own, so a fetch script is a courtesy for repo size, not a licence
requirement.

### Rendering approach

Constrained by `environment-report.md` C1 — Pillow on Windows has no RAQM, so
there is no native shaping or bidi. Pipeline:

```
logical text  ──arabic_reshaper.reshape──▶ contextual forms
              ──bidi.get_display────────▶ visual order
              ──PIL.ImageDraw.text──────▶ pixels
```

**Invariant: ground truth is written from the logical string, never the shaped
one.** Shaping is not length-preserving — lam-alef collapses two codepoints into
one ligature — so any attempt to derive character offsets from the visual string
is wrong. The generator records, per text run: logical text, font, size, anchor,
and the measured pixel box, and derives per-word boxes by measuring cumulative
advance widths on the *shaped* string while indexing words in the *logical*
string.

This word-box derivation is the single most error-prone part of the generator.
It gets a dedicated test that renders a known string and asserts each word box
contains dark pixels and does not overlap its neighbours.

### Document schema (generator ground truth)

```jsonc
{
  "doc_id": "syn-000042",
  "seed": 42,
  "language": "mixed",                  // ar | en | mixed
  "template": "two_column_header_v1",
  "currency": "AED",
  "page_size": [1240, 1754],            // 150 DPI A4
  "degradations": [
    {"kind": "rotate",  "params": {"degrees": -1.4}},
    {"kind": "jpeg",    "params": {"quality": 62}},
    {"kind": "shadow",  "params": {"corner": "tl", "strength": 0.22}}
  ],
  "fields": {
    "invoice_number": {
      "value": "INV-2026-000417",
      "normalized_value": "INV-2026-000417",
      "language": "en",
      "page_number": 1,
      "bbox": {"x0": 812, "y0": 214, "x1": 1064, "y1": 244,
               "page_width": 1240, "page_height": 1754},
      "label_text": "Invoice No. / رقم الفاتورة"
    }
    // ... every field in the invoice schema
  },
  "line_items": [
    {"row_index": 0,
     "description": {"value": "خدمات استشارية", "bbox": {...}},
     "quantity":   {"value": "3",      "normalized_value": 3,      "bbox": {...}},
     "unit_price": {"value": "1250.00","normalized_value": 1250.00,"bbox": {...}},
     "tax":        {"value": "187.50", "normalized_value": 187.50, "bbox": {...}},
     "total":      {"value": "3937.50","normalized_value": 3937.50,"bbox": {...}}}
  ],
  "tokens": [
    {"text": "INV-2026-000417", "bbox": {...}, "script": "latn", "page_number": 1}
  ]
}
```

The `tokens` array is what the `oracle` OCR provider replays, giving the
extraction stage a perfect-OCR input for deterministic testing.

### Arithmetic realism

Generated amounts must actually reconcile: `sum(line_item.total) == subtotal`,
`vat_amount == round(subtotal * rate, 2)`, `total == subtotal + vat`. VAT rates
are 5% for AED, 15% for SAR, 0% for USD export invoices. If the generator emits
documents that do not reconcile, the arithmetic-validation confidence signal
becomes untestable.

Identifiers follow plausible formats: `INV-YYYY-NNNNNN`, `PO-YYYY-NNNN`, UAE TRN
as 15 digits, Saudi VAT number as 15 digits starting and ending with 3.

### Degradations

| v0.1 | v0.2 |
|---|---|
| rotation (±5°, and 90° steps) | perspective warp |
| gaussian blur | partial obstruction / occlusion |
| JPEG compression | stamp and signature overlays |
| gaussian + salt-pepper scan noise | fold/crease lines |
| low contrast / brightness shift | |
| soft corner shadow | |

Rotation and perspective both require transforming every ground-truth box by the
same matrix. Rotation is straightforward; perspective needs a homography applied
to four corners and then an axis-aligned re-fit, which loses tightness. That is
why perspective is deferred — see the pushback section in `PRD.md`.

### Determinism and repo hygiene

- One `--seed` controls layout, content, font choice and degradation.
- Two runs at the same seed must produce byte-identical PNGs; asserted by a test
  comparing SHA-256 digests.
- `data/synthetic/` is gitignored. Only a **tiny fixture set (≤ 6 documents,
  one per language and template)** is committed under `data/samples/`, for tests
  that must run without generation.
- Generation is a documented command, so any reviewer can reproduce the full
  corpus rather than trusting committed blobs.

### v0.1 corpus

| Split | Arabic | English | Mixed | Total |
|---|---|---|---|---|
| dev | 20 | 20 | 20 | 60 |
| eval (held-out fonts + templates) | 15 | 15 | 15 | 45 |

105 documents. At ~28 s/page CPU OCR that is roughly 50 minutes of wall time for
a full evaluation run — acceptable for a nightly or on-demand command, and the
reason evaluation is a CLI and not a CI-on-every-push job. CI runs the `oracle`
provider instead, which is instant.

## Data safety rules

- Only synthetic or the listed public datasets. Never employer, customer or
  confidential documents.
- No real TRNs, real vendor names, real addresses or real bank details, even as
  "realistic" examples. Vendor names are drawn from a fabricated list.
- No dataset binaries committed. No model weights committed.
- Document content never appears in logs.
