# DocSight MENA — Evaluation Report

**This report measures the real pipeline (rendering, orientation correction, easyocr OCR, normalization, rule-based field extraction) against a synthetic, held-out-font corpus. It is not a measurement of real-world accuracy.** See Limitations.

- Run ID: `01KZ8CKQHYDJP1W9RKEY2ECSVN`
- Generated: 2026-08-05T07:18:38.398968+00:00
- Git commit: `6cec0a0600b4b95b4a1b3a39808c7a15c75a1dfe`
- Wall time: 110.8 s for 36 attempted documents

## Environment

| | |
|---|---|
| OCR provider | `easyocr` |
| Device | `cuda` |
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

Every document is run through the real production pipeline (`docsight.pipeline.run_pipeline`) **twice**: once with the `oracle` provider, which replays the generator's own ground-truth tokens (used as the reference OCR transcript and as an extraction-quality baseline with recognition held perfect), and once with the real provider under test (`easyocr`). A document where either run raises an exception is excluded from every metric and recorded in `document_failures` — never partially scored, never silently dropped.

OCR text metrics compare the real transcript against the oracle-assembled reference; both are built by the identical reading-order logic (`docsight.text.reading_order.assemble_lines`), so a WER difference reflects real OCR behaviour, not two different ordering algorithms. Extraction metrics compare the real pipeline's extracted invoice against the generator's ground truth.

Processed: 36 succeeded, 0 failed, 36 attempted.

## Results — overall

### OCR quality

| Metric | Value |
|---|---|
| Character error rate (CER) | 16.1% (3285 errors / 20353 chars, 36/36 docs) |
| Word error rate (WER) | 34.7% (1039 errors / 2994 chars, 36/36 docs) |
| Digit error rate | 7.2% (356 errors / 4979 chars, 36/36 docs) |

### Field extraction

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 32.1% |
| Normalized field exact match (micro) | 39.3% |
| Field-level exact match (macro, mean over fields) | 32.1% |
| Normalized field exact match (macro) | 39.3% |
| Precision | 64.1% |
| Recall | 50.4% |
| F1 | 56.4% |

### Line items

| Metric | Value |
|---|---|
| Row-count match rate | 77.8% (28/36 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 58.2% |
| Cell accuracy — `description` | 59.7% |
| Cell accuracy — `quantity` | 28.2% |
| Cell accuracy — `tax` | 78.2% |
| Cell accuracy — `total` | 78.2% |
| Cell accuracy — `unit_price` | 46.8% |

### Arithmetic consistency

`subtotal + vat == total` held on 19/21 evaluable documents (90.5%); 15 document(s) had a missing amount and could not be evaluated.

### Performance

| Stage | N | p50 | p95 | mean | min | max |
|---|---|---|---|---|---|---|
| Total | 36 | 2,304 ms | 2,688 ms | 2,308 ms | 1,878 ms | 3,073 ms |
| OCR | 36 | 2,252 ms | 2,628 ms | 2,249 ms | 1,818 ms | 3,019 ms |
| Extraction | 36 | 32 ms | 46 ms | 34 ms | 18 ms | 61 ms |

### Confidence and calibration

**Confidence vs. correctness** (fields the system actually attempted):

- Mean confidence when correct: 0.801 (n=198)
- Mean confidence when incorrect: 0.627 (n=111)
- Gap (correct minus incorrect): 0.175 — positive and large is the healthy direction; near zero means confidence carries little information about correctness.

**Review flag quality** — recall is ranked above precision: a wrong field that is not flagged is the worst outcome for a reviewer.

- Review recall (of wrong fields, fraction flagged): 89.9%
- Review precision (of flagged fields, fraction actually wrong): 78.3%

**Expected calibration error (ECE): 0.125** (n=309, >= 200 required).

## Oracle OCR vs. real OCR — overall

Isolates extraction-rule quality from recognition quality: the left column runs the same extraction code on perfect (ground-truth) OCR input, so any gap between the columns is attributable to OCR, not to the rules.

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 39.3% | +60.7 pts |
| Field F1 | 100.0% | 56.4% | +43.6 pts |
| Line-item cell accuracy | 100.0% | 58.2% | +41.8 pts |
| Arithmetic consistency rate | 100.0% | 90.5% | +9.5 pts |

## Results — English

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 2.4% (144 errors / 5996 chars, 12/12 docs) |
| Word error rate (WER) | 14.5% (124 errors / 853 chars, 12/12 docs) |
| Digit error rate | 3.3% (55 errors / 1669 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 50.6% |
| Normalized field exact match (micro) | 57.7% |
| Field-level exact match (macro, mean over fields) | 50.6% |
| Normalized field exact match (macro) | 57.7% |
| Precision | 83.6% |
| Recall | 65.1% |
| F1 | 73.2% |

**Line items**

| Metric | Value |
|---|---|
| Row-count match rate | 100.0% (12/12 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 75.7% |
| Cell accuracy — `description` | 97.6% |
| Cell accuracy — `quantity` | 26.2% |
| Cell accuracy — `tax` | 100.0% |
| Cell accuracy — `total` | 100.0% |
| Cell accuracy — `unit_price` | 54.8% |

**Arithmetic:** `subtotal + vat == total` held on 8/8 evaluable documents (100.0%); 4 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 57.7% | +42.3 pts |
| Field F1 | 100.0% | 73.2% | +26.8 pts |
| Line-item cell accuracy | 100.0% | 75.7% | +24.3 pts |
| Arithmetic consistency rate | 100.0% | 100.0% | +0.0 pts |

## Results — Arabic

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 14.7% (970 errors / 6588 chars, 12/12 docs) |
| Word error rate (WER) | 35.8% (327 errors / 913 chars, 12/12 docs) |
| Digit error rate | 4.0% (70 errors / 1741 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 36.9% |
| Normalized field exact match (micro) | 44.0% |
| Field-level exact match (macro, mean over fields) | 36.9% |
| Normalized field exact match (macro) | 44.0% |
| Precision | 62.2% |
| Recall | 60.2% |
| F1 | 61.2% |

**Line items**

| Metric | Value |
|---|---|
| Row-count match rate | 58.3% (7/12 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 49.1% |
| Cell accuracy — `description` | 40.9% |
| Cell accuracy — `quantity` | 36.4% |
| Cell accuracy — `tax` | 59.1% |
| Cell accuracy — `total` | 59.1% |
| Cell accuracy — `unit_price` | 50.0% |

**Arithmetic:** `subtotal + vat == total` held on 11/12 evaluable documents (91.7%); 0 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 44.0% | +56.0 pts |
| Field F1 | 100.0% | 61.2% | +38.8 pts |
| Line-item cell accuracy | 100.0% | 49.1% | +50.9 pts |
| Arithmetic consistency rate | 100.0% | 91.7% | +8.3 pts |

## Results — Mixed

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 27.9% (2171 errors / 7769 chars, 12/12 docs) |
| Word error rate (WER) | 47.9% (588 errors / 1228 chars, 12/12 docs) |
| Digit error rate | 14.7% (231 errors / 1569 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 8.9% |
| Normalized field exact match (micro) | 16.1% |
| Field-level exact match (macro, mean over fields) | 8.9% |
| Normalized field exact match (macro) | 16.1% |
| Precision | 36.5% |
| Recall | 22.3% |
| F1 | 27.7% |

**Line items**

| Metric | Value |
|---|---|
| Row-count match rate | 75.0% (9/12 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 49.5% |
| Cell accuracy — `description` | 39.5% |
| Cell accuracy — `quantity` | 21.1% |
| Cell accuracy — `tax` | 76.3% |
| Cell accuracy — `total` | 76.3% |
| Cell accuracy — `unit_price` | 34.2% |

**Arithmetic:** `subtotal + vat == total` held on 0/1 evaluable documents (0.0%); 11 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 16.1% | +83.9 pts |
| Field F1 | 100.0% | 27.7% | +72.3 pts |
| Line-item cell accuracy | 100.0% | 49.5% | +50.5 pts |
| Arithmetic consistency rate | 100.0% | 0.0% | +100.0 pts |

## Results by field (overall)

| Field | Docs | Exact match | Normalized match (accuracy) | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| `currency` | 36 | 50.0% | 50.0% | 60.0% | 75.0% | 66.7% |
| `customer_name` | 36 | 55.6% | 55.6% | 80.0% | 64.5% | 71.4% |
| `document_type` | 36 | 0.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| `due_date` | 36 | 5.6% | 5.6% | 100.0% | 5.6% | 10.5% |
| `invoice_number` | 36 | 22.2% | 22.2% | 100.0% | 22.2% | 36.4% |
| `issue_date` | 36 | 0.0% | 0.0% | n/a | 0.0% | n/a |
| `payment_terms` | 36 | 36.1% | 36.1% | 61.9% | 46.4% | 53.1% |
| `purchase_order_number` | 36 | 0.0% | 0.0% | 0.0% | 0.0% | n/a |
| `subtotal` | 36 | 77.8% | 77.8% | 96.6% | 80.0% | 87.5% |
| `total_amount` | 36 | 75.0% | 75.0% | 93.1% | 79.4% | 85.7% |
| `vat_amount` | 36 | 55.6% | 55.6% | 62.5% | 83.3% | 71.4% |
| `vendor_address` | 36 | 13.9% | 13.9% | 16.1% | 50.0% | 24.4% |
| `vendor_name` | 36 | 52.8% | 52.8% | 57.6% | 86.4% | 69.1% |
| `vendor_tax_registration_number` | 36 | 5.6% | 5.6% | 8.3% | 14.3% | 10.5% |

## Representative failures

| Field | Document | Language | Expected | Predicted | Confidence | Flagged |
|---|---|---|---|---|---|---|
| `currency` | eval-en-001 | en | `SAR` | `USD` | 0.82 | no |
| `currency` | eval-en-002 | en | `SAR` | `USD` | 0.81 | no |
| `currency` | eval-en-007 | en | `SAR` | `USD` | 0.77 | no |
| `customer_name` | eval-ar-000 | ar | `مؤسسة رياح الشمال` | `مؤسسة الشمال` | 0.54 | yes |
| `customer_name` | eval-ar-005 | ar | `صناعات ساحة النخيل` | `None` | 0.00 | yes |
| `customer_name` | eval-ar-007 | ar | `بوابة العنبر للتجارة` | `بوابة العنبد للتجارة` | 0.72 | yes |
| `due_date` | eval-en-000 | en | `2026-06-28` | `None` | 0.00 | yes |
| `due_date` | eval-en-001 | en | `2026-12-11` | `None` | 0.00 | yes |
| `due_date` | eval-en-002 | en | `2026-02-22` | `None` | 0.00 | yes |
| `invoice_number` | eval-en-000 | en | `INV-2026-612317` | `None` | 0.00 | yes |
| `invoice_number` | eval-en-004 | en | `INV-2026-050049` | `None` | 0.00 | yes |
| `invoice_number` | eval-en-005 | en | `INV-2026-213089` | `None` | 0.00 | yes |
| `issue_date` | eval-en-000 | en | `2026-05-14` | `None` | 0.00 | yes |
| `issue_date` | eval-en-001 | en | `2026-11-26` | `None` | 0.00 | yes |
| `issue_date` | eval-en-002 | en | `2026-01-08` | `None` | 0.00 | yes |
| `line_items.description` | eval-en-010 | en | `Site survey` | `Site surve|` | 0.58 | yes |
| `line_items.description` | eval-ar-000 | ar | `الطباعة والقرطاسية` | `None` | 0.00 | no |
| `line_items.description` | eval-ar-000 | ar | `معدات السلامة` | `None` | 0.00 | no |
| `line_items.quantity` | eval-en-000 | en | `10` | `10130.00` | 1.00 | no |
| `line_items.quantity` | eval-en-000 | en | `1` | `1395.50` | 0.44 | yes |
| `line_items.quantity` | eval-en-000 | en | `17` | `172195.00` | 0.99 | no |
| `line_items.tax` | eval-ar-000 | ar | `281.93` | `None` | 0.00 | no |
| `line_items.tax` | eval-ar-000 | ar | `7471.88` | `None` | 0.00 | no |
| `line_items.tax` | eval-ar-000 | ar | `8142.75` | `None` | 0.00 | no |
| `line_items.total` | eval-ar-000 | ar | `1879.50` | `None` | 0.00 | no |
| `line_items.total` | eval-ar-000 | ar | `49812.50` | `None` | 0.00 | no |
| `line_items.total` | eval-ar-000 | ar | `54285.00` | `None` | 0.00 | no |
| `line_items.unit_price` | eval-en-000 | en | `130.00` | `None` | 0.00 | yes |
| `line_items.unit_price` | eval-en-000 | en | `1395.50` | `None` | 0.00 | yes |
| `line_items.unit_price` | eval-en-000 | en | `2195.00` | `None` | 0.00 | yes |
| `payment_terms` | eval-en-000 | en | `Net 30 days` | `None` | 0.00 | yes |
| `payment_terms` | eval-en-002 | en | `Due on receipt` | `None` | 0.00 | yes |
| `payment_terms` | eval-en-006 | en | `Net 45 days` | `Net 4S days` | 0.70 | yes |
| `purchase_order_number` | eval-en-000 | en | `PO-2026-5243` | `None` | 0.00 | yes |
| `purchase_order_number` | eval-en-001 | en | `PO-2026-3110` | `None` | 0.00 | yes |
| `purchase_order_number` | eval-en-002 | en | `PO-2026-9139` | `None` | 0.00 | yes |
| `subtotal` | eval-ar-010 | ar | `113320.00` | `50113320.00` | 0.77 | no |
| `subtotal` | eval-mixed-001 | mixed | `141309.50` | `None` | 0.00 | yes |
| `subtotal` | eval-mixed-004 | mixed | `138288.00` | `None` | 0.00 | yes |
| `total_amount` | eval-ar-000 | ar | `190910.93` | `90910.93` | 0.54 | yes |
| `total_amount` | eval-ar-010 | ar | `113320.00` | `50113320.00` | 0.63 | yes |
| `total_amount` | eval-mixed-001 | mixed | `141309.50` | `None` | 0.00 | yes |
| `vat_amount` | eval-en-000 | en | `0.00` | `None` | 0.00 | yes |
| `vat_amount` | eval-en-004 | en | `0.00` | `None` | 0.00 | yes |
| `vat_amount` | eval-en-005 | en | `0.00` | `None` | 0.00 | yes |
| `vendor_address` | eval-en-000 | en | `367 Sheikh Zayed Road, Dubai` | `None` | 0.00 | yes |
| `vendor_address` | eval-en-001 | en | `248 King Fahd Road, Jeddah` | `248 King Fahd Road Jeddah` | 0.60 | yes |
| `vendor_address` | eval-en-002 | en | `99 Olaya Street, Dubai` | `TRN:  329084704421193` | 0.68 | yes |
| `vendor_name` | eval-ar-004 | ar | `النور للتجارة ذ.م.م` | `النور للتجارة ذ.م .م` | 0.39 | yes |
| `vendor_name` | eval-ar-005 | ar | `أفق الخليج للتوريدات` | `افق الخليج للتوايداا` | 0.57 | yes |
| `vendor_name` | eval-ar-006 | ar | `النور للتجارة ذ.م.م` | `النور للتجارة ذ.م .م` | 0.39 | yes |
| `vendor_tax_registration_number` | eval-en-000 | en | `115062057645687` | `Due Date   28/06/2026` | 0.56 | yes |
| `vendor_tax_registration_number` | eval-en-001 | en | `346071986519503` | `None` | 0.00 | yes |
| `vendor_tax_registration_number` | eval-en-002 | en | `329084704421193` | `None` | 0.00 | yes |

Showing 54 of 565 recorded mismatches (up to 3 per field). The complete list, including every line-item cell mismatch, is in `failures.json`.

## Limitations

- Synthetic corpus only. These numbers measure the system against its own renderer and do not predict accuracy on real-world scanned invoices - no public Arabic invoice dataset with field-level ground truth exists (docs/data-strategy.md).
- The evaluation typeface (Scheherazade New) is held out from the three development fonts, but it is a single font, not a representative sample of typefaces - 'held out' here means 'not used during development,' not broad font coverage.
- Documents are undegraded: no rotation, blur, compression artefacts, or perspective distortion. Real scans are noisier than this corpus.
- A document where either the oracle or the real pipeline run raised an exception is excluded entirely from every metric, not partially scored. See document_failures for the full list; their exclusion changes denominators and is not hidden by padding them back in.

- No documents failed entirely; all attempted documents contributed to every metric above.

## Reproduce this evaluation

```bash
python -m evaluation.run --provider easyocr --device cuda --no-held-out-fonts
```
