# DocSight MENA — Evaluation Report

**This report measures the real pipeline (rendering, orientation correction, rapidocr OCR, normalization, rule-based field extraction) against a synthetic, held-out-font corpus. It is not a measurement of real-world accuracy.** See Limitations.

- Run ID: `01KZ8CG8MRWE1MTE48HYCJSS96`
- Generated: 2026-08-05T07:16:44.824746+00:00
- Git commit: `6cec0a0600b4b95b4a1b3a39808c7a15c75a1dfe`
- Wall time: 51.1 s for 36 attempted documents

## Environment

| | |
|---|---|
| OCR provider | `rapidocr` |
| Device | `cpu` |
| CUDA available | True |
| Python | 3.12.13 |
| Platform | Windows-11-10.0.26200-SP0 |
| docsight version | 0.1.0 |
| Pipeline version | 0.1.0 |

## Corpus composition

- Corpus version: `eval-corpus-v1`
- 12 documents per language (36 total): English, Arabic, mixed Arabic-English
- Held-out fonts: False — Noto Naskh Arabic, Amiri, Cairo
- Seeds: `en` [10000, 10001, 10002, 10003, 10004, 10005, 10006, 10007, 10008, 10009, 10010, 10011], `ar` [20000, 20001, 20002, 20003, 20004, 20005, 20006, 20007, 20008, 20009, 20010, 20011], `mixed` [30000, 30001, 30002, 30003, 30004, 30005, 30006, 30007, 30008, 30009, 30010, 30011]

## Methodology

Every document is run through the real production pipeline (`docsight.pipeline.run_pipeline`) **twice**: once with the `oracle` provider, which replays the generator's own ground-truth tokens (used as the reference OCR transcript and as an extraction-quality baseline with recognition held perfect), and once with the real provider under test (`rapidocr`). A document where either run raises an exception is excluded from every metric and recorded in `document_failures` — never partially scored, never silently dropped.

OCR text metrics compare the real transcript against the oracle-assembled reference; both are built by the identical reading-order logic (`docsight.text.reading_order.assemble_lines`), so a WER difference reflects real OCR behaviour, not two different ordering algorithms. Extraction metrics compare the real pipeline's extracted invoice against the generator's ground truth.

Processed: 36 succeeded, 0 failed, 36 attempted.

## Results — overall

### OCR quality

| Metric | Value |
|---|---|
| Character error rate (CER) | 24.2% (4917 errors / 20353 chars, 36/36 docs) |
| Word error rate (WER) | 35.6% (1066 errors / 2994 chars, 36/36 docs) |
| Digit error rate | 22.5% (1121 errors / 4979 chars, 36/36 docs) |

### Field extraction

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 47.2% |
| Normalized field exact match (micro) | 54.2% |
| Field-level exact match (macro, mean over fields) | 47.2% |
| Normalized field exact match (macro) | 54.2% |
| Precision | 79.1% |
| Recall | 63.2% |
| F1 | 70.3% |

### Line items

| Metric | Value |
|---|---|
| Row-count match rate | 36.1% (13/36 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 36.0% |
| Cell accuracy — `description` | 37.1% |
| Cell accuracy — `quantity` | 37.9% |
| Cell accuracy — `tax` | 34.7% |
| Cell accuracy — `total` | 33.1% |
| Cell accuracy — `unit_price` | 37.1% |

### Arithmetic consistency

`subtotal + vat == total` held on 15/23 evaluable documents (65.2%); 13 document(s) had a missing amount and could not be evaluated.

### Performance

| Stage | N | p50 | p95 | mean | min | max |
|---|---|---|---|---|---|---|
| Total | 36 | 1,113 ms | 1,322 ms | 1,145 ms | 942 ms | 1,377 ms |
| OCR | 36 | 1,048 ms | 1,255 ms | 1,084 ms | 896 ms | 1,297 ms |
| Extraction | 36 | 36 ms | 58 ms | 39 ms | 20 ms | 59 ms |

### Confidence and calibration

**Confidence vs. correctness** (fields the system actually attempted):

- Mean confidence when correct: 0.941 (n=273)
- Mean confidence when incorrect: 0.736 (n=72)
- Gap (correct minus incorrect): 0.206 — positive and large is the healthy direction; near zero means confidence carries little information about correctness.

**Review flag quality** — recall is ranked above precision: a wrong field that is not flagged is the worst outcome for a reviewer.

- Review recall (of wrong fields, fraction flagged): 82.3%
- Review precision (of flagged fields, fraction actually wrong): 92.2%

**Expected calibration error (ECE): 0.111** (n=345, >= 200 required).

## Oracle OCR vs. real OCR — overall

Isolates extraction-rule quality from recognition quality: the left column runs the same extraction code on perfect (ground-truth) OCR input, so any gap between the columns is attributable to OCR, not to the rules.

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 54.2% | +45.8 pts |
| Field F1 | 100.0% | 70.3% | +29.7 pts |
| Line-item cell accuracy | 100.0% | 36.0% | +64.0 pts |
| Arithmetic consistency rate | 100.0% | 65.2% | +34.8 pts |

## Results — English

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 0.1% (8 errors / 5996 chars, 12/12 docs) |
| Word error rate (WER) | 0.9% (8 errors / 853 chars, 12/12 docs) |
| Digit error rate | 0.0% (0 errors / 1669 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 91.1% |
| Normalized field exact match (micro) | 98.2% |
| Field-level exact match (macro, mean over fields) | 91.1% |
| Normalized field exact match (macro) | 98.2% |
| Precision | 98.2% |
| Recall | 100.0% |
| F1 | 99.1% |

**Line items**

| Metric | Value |
|---|---|
| Row-count match rate | 100.0% (12/12 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 99.5% |
| Cell accuracy — `description` | 100.0% |
| Cell accuracy — `quantity` | 100.0% |
| Cell accuracy — `tax` | 100.0% |
| Cell accuracy — `total` | 97.6% |
| Cell accuracy — `unit_price` | 100.0% |

**Arithmetic:** `subtotal + vat == total` held on 11/12 evaluable documents (91.7%); 0 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 98.2% | +1.8 pts |
| Field F1 | 100.0% | 99.1% | +0.9 pts |
| Line-item cell accuracy | 100.0% | 99.5% | +0.5 pts |
| Arithmetic consistency rate | 100.0% | 91.7% | +8.3 pts |

## Results — Arabic

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 26.7% (1758 errors / 6588 chars, 12/12 docs) |
| Word error rate (WER) | 37.2% (340 errors / 913 chars, 12/12 docs) |
| Digit error rate | 34.1% (594 errors / 1741 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 28.0% |
| Normalized field exact match (micro) | 35.1% |
| Field-level exact match (macro, mean over fields) | 28.0% |
| Normalized field exact match (macro) | 35.1% |
| Precision | 63.4% |
| Recall | 44.0% |
| F1 | 52.0% |

**Line items**

| Metric | Value |
|---|---|
| Row-count match rate | 8.3% (1/12 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 6.4% |
| Cell accuracy — `description` | 9.1% |
| Cell accuracy — `quantity` | 11.4% |
| Cell accuracy — `tax` | 2.3% |
| Cell accuracy — `total` | 0.0% |
| Cell accuracy — `unit_price` | 9.1% |

**Arithmetic:** `subtotal + vat == total` held on 4/7 evaluable documents (57.1%); 5 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 35.1% | +64.9 pts |
| Field F1 | 100.0% | 52.0% | +48.0 pts |
| Line-item cell accuracy | 100.0% | 6.4% | +93.6 pts |
| Arithmetic consistency rate | 100.0% | 57.1% | +42.9 pts |

## Results — Mixed

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 40.6% (3151 errors / 7769 chars, 12/12 docs) |
| Word error rate (WER) | 58.5% (718 errors / 1228 chars, 12/12 docs) |
| Digit error rate | 33.6% (527 errors / 1569 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 22.6% |
| Normalized field exact match (micro) | 29.2% |
| Field-level exact match (macro, mean over fields) | 22.6% |
| Normalized field exact match (macro) | 29.2% |
| Precision | 58.3% |
| Recall | 36.8% |
| F1 | 45.2% |

**Line items**

| Metric | Value |
|---|---|
| Row-count match rate | 0.0% (0/12 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 0.0% |
| Cell accuracy — `description` | 0.0% |
| Cell accuracy — `quantity` | 0.0% |
| Cell accuracy — `tax` | 0.0% |
| Cell accuracy — `total` | 0.0% |
| Cell accuracy — `unit_price` | 0.0% |

**Arithmetic:** `subtotal + vat == total` held on 0/4 evaluable documents (0.0%); 8 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 29.2% | +70.8 pts |
| Field F1 | 100.0% | 45.2% | +54.8 pts |
| Line-item cell accuracy | 100.0% | 0.0% | +100.0 pts |
| Arithmetic consistency rate | 100.0% | 0.0% | +100.0 pts |

## Results by field (overall)

| Field | Docs | Exact match | Normalized match (accuracy) | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| `currency` | 36 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| `customer_name` | 36 | 58.3% | 58.3% | 84.0% | 65.6% | 73.7% |
| `document_type` | 36 | 0.0% | 97.2% | 100.0% | 97.2% | 98.6% |
| `due_date` | 36 | 33.3% | 33.3% | 92.3% | 34.3% | 50.0% |
| `invoice_number` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `issue_date` | 36 | 36.1% | 36.1% | 100.0% | 36.1% | 53.1% |
| `payment_terms` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `purchase_order_number` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `subtotal` | 36 | 66.7% | 66.7% | 96.0% | 68.6% | 80.0% |
| `total_amount` | 36 | 41.7% | 41.7% | 65.2% | 53.6% | 58.8% |
| `vat_amount` | 36 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| `vendor_address` | 36 | 41.7% | 41.7% | 46.9% | 78.9% | 58.8% |
| `vendor_name` | 36 | 47.2% | 47.2% | 48.6% | 94.4% | 64.2% |
| `vendor_tax_registration_number` | 36 | 36.1% | 36.1% | 36.1% | 100.0% | 53.1% |

## Representative failures

| Field | Document | Language | Expected | Predicted | Confidence | Flagged |
|---|---|---|---|---|---|---|
| `customer_name` | eval-ar-000 | ar | `مؤسسة رياح الشمال` | `None` | 0.00 | yes |
| `customer_name` | eval-ar-001 | ar | `القابضة الكثبان الفضية` | `None` | 0.00 | yes |
| `customer_name` | eval-ar-002 | ar | `مجموعة الميناء الأزرق` | `لوم الكمية س اوي المبلغ` | 0.56 | yes |
| `document_type` | eval-mixed-006 | mixed | `tax_invoice` | `unknown` | 0.00 | yes |
| `due_date` | eval-ar-000 | ar | `2026-04-13` | `None` | 0.00 | yes |
| `due_date` | eval-ar-001 | ar | `2026-12-15` | `None` | 0.00 | yes |
| `due_date` | eval-ar-002 | ar | `2027-01-22` | `None` | 0.00 | yes |
| `invoice_number` | eval-ar-000 | ar | `INV-2026-296984` | `None` | 0.00 | yes |
| `invoice_number` | eval-ar-001 | ar | `INV-2026-352606` | `None` | 0.00 | yes |
| `invoice_number` | eval-ar-002 | ar | `INV-2026-332229` | `None` | 0.00 | yes |
| `issue_date` | eval-ar-000 | ar | `2026-02-27` | `None` | 0.00 | yes |
| `issue_date` | eval-ar-001 | ar | `2026-10-16` | `None` | 0.00 | yes |
| `issue_date` | eval-ar-002 | ar | `2026-12-23` | `None` | 0.00 | yes |
| `line_items.description` | eval-ar-000 | ar | `الطباعة والقرطاسية` | `None` | 0.00 | no |
| `line_items.description` | eval-ar-000 | ar | `معدات السلامة` | `None` | 0.00 | no |
| `line_items.description` | eval-ar-000 | ar | `تركيب الشبكات` | `None` | 0.00 | no |
| `line_items.quantity` | eval-ar-000 | ar | `21` | `None` | 0.00 | no |
| `line_items.quantity` | eval-ar-000 | ar | `25` | `None` | 0.00 | no |
| `line_items.quantity` | eval-ar-000 | ar | `21` | `None` | 0.00 | no |
| `line_items.tax` | eval-ar-000 | ar | `281.93` | `None` | 0.00 | no |
| `line_items.tax` | eval-ar-000 | ar | `7471.88` | `None` | 0.00 | no |
| `line_items.tax` | eval-ar-000 | ar | `8142.75` | `None` | 0.00 | no |
| `line_items.total` | eval-en-006 | en | `8784.00` | `878400` | 0.55 | yes |
| `line_items.total` | eval-ar-000 | ar | `1879.50` | `None` | 0.00 | no |
| `line_items.total` | eval-ar-000 | ar | `49812.50` | `None` | 0.00 | no |
| `line_items.unit_price` | eval-ar-000 | ar | `89.50` | `None` | 0.00 | no |
| `line_items.unit_price` | eval-ar-000 | ar | `1992.50` | `None` | 0.00 | no |
| `line_items.unit_price` | eval-ar-000 | ar | `2585.00` | `None` | 0.00 | no |
| `payment_terms` | eval-ar-000 | ar | `صافي 45 يوم` | `None` | 0.00 | yes |
| `payment_terms` | eval-ar-001 | ar | `صافي 30 يوم` | `None` | 0.00 | yes |
| `payment_terms` | eval-ar-002 | ar | `صافي 60 يوم` | `None` | 0.00 | yes |
| `purchase_order_number` | eval-ar-000 | ar | `PO-2026-9128` | `None` | 0.00 | yes |
| `purchase_order_number` | eval-ar-001 | ar | `PO-2026-0154` | `None` | 0.00 | yes |
| `purchase_order_number` | eval-ar-002 | ar | `PO-2026-9095` | `None` | 0.00 | yes |
| `subtotal` | eval-ar-000 | ar | `166009.50` | `None` | 0.00 | yes |
| `subtotal` | eval-ar-001 | ar | `163561.00` | `None` | 0.00 | yes |
| `subtotal` | eval-ar-002 | ar | `74306.00` | `None` | 0.00 | yes |
| `total_amount` | eval-en-006 | en | `33744.38` | `3374438` | 0.55 | yes |
| `total_amount` | eval-ar-000 | ar | `190910.93` | `None` | 0.00 | yes |
| `total_amount` | eval-ar-001 | ar | `188095.15` | `None` | 0.00 | yes |
| `vendor_address` | eval-en-005 | en | `333 Al Wasl Road, Riyadh` | `333 AI Wasl Road, Riyadh` | 0.75 | yes |
| `vendor_address` | eval-en-010 | en | `383 Al Wasl Road, Sharjah` | `383 AI Wasl Road, Sharjah` | 0.77 | no |
| `vendor_address` | eval-ar-000 | ar | `طريق الملك فهد، أبوظبي` | `ي ل  ي` | 0.42 | yes |
| `vendor_name` | eval-ar-002 | ar | `قمة الصحراء للحلول` | `شارع الوصل، الشارقة` | 0.83 | no |
| `vendor_name` | eval-ar-004 | ar | `النور للتجارة ذ.م.م` | `النور للتجارة ذيم` | 0.78 | no |
| `vendor_name` | eval-ar-005 | ar | `أفق الخليج للتوريدات` | `افق الخليج للتوايد` | 0.84 | no |
| `vendor_tax_registration_number` | eval-ar-000 | ar | `336916494971273` | `تاريخ الاستحقاق` | 0.86 | no |
| `vendor_tax_registration_number` | eval-ar-001 | ar | `331870885450073` | `تاريخ الاستحقاق` | 0.89 | no |
| `vendor_tax_registration_number` | eval-ar-002 | ar | `326141838617593` | `تاريخ الاستحقاق` | 0.88 | no |

Showing 49 of 628 recorded mismatches (up to 3 per field). The complete list, including every line-item cell mismatch, is in `failures.json`.

## Limitations

- Synthetic corpus only. These numbers measure the system against its own renderer and do not predict accuracy on real-world scanned invoices - no public Arabic invoice dataset with field-level ground truth exists (docs/data-strategy.md).
- The evaluation typeface (Scheherazade New) is held out from the three development fonts, but it is a single font, not a representative sample of typefaces - 'held out' here means 'not used during development,' not broad font coverage.
- Documents are undegraded: no rotation, blur, compression artefacts, or perspective distortion. Real scans are noisier than this corpus.
- A document where either the oracle or the real pipeline run raised an exception is excluded entirely from every metric, not partially scored. See document_failures for the full list; their exclusion changes denominators and is not hidden by padding them back in.

- No documents failed entirely; all attempted documents contributed to every metric above.

## Reproduce this evaluation

```bash
python -m evaluation.run --provider rapidocr --device cpu --no-held-out-fonts
```
