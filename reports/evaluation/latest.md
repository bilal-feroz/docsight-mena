# DocSight MENA — Evaluation Report

**This report measures the real pipeline (rendering, orientation correction, easyocr OCR, normalization, rule-based field extraction) against a synthetic, held-out-font corpus. It is not a measurement of real-world accuracy.** See Limitations.

- Run ID: `01KZ8B2M7FYZ1SC42N732RHZX4`
- Generated: 2026-08-05T06:51:49.359634+00:00
- Git commit: `29b0ccedd27fedbe47d8110cec8dcf7cedb303c7`
- Wall time: 92.2 s for 36 attempted documents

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
- Held-out fonts: True — Scheherazade New
- Seeds: `en` [10000, 10001, 10002, 10003, 10004, 10005, 10006, 10007, 10008, 10009, 10010, 10011], `ar` [20000, 20001, 20002, 20003, 20004, 20005, 20006, 20007, 20008, 20009, 20010, 20011], `mixed` [30000, 30001, 30002, 30003, 30004, 30005, 30006, 30007, 30008, 30009, 30010, 30011]

## Methodology

Every document is run through the real production pipeline (`docsight.pipeline.run_pipeline`) **twice**: once with the `oracle` provider, which replays the generator's own ground-truth tokens (used as the reference OCR transcript and as an extraction-quality baseline with recognition held perfect), and once with the real provider under test (`easyocr`). A document where either run raises an exception is excluded from every metric and recorded in `document_failures` — never partially scored, never silently dropped.

OCR text metrics compare the real transcript against the oracle-assembled reference; both are built by the identical reading-order logic (`docsight.text.reading_order.assemble_lines`), so a WER difference reflects real OCR behaviour, not two different ordering algorithms. Extraction metrics compare the real pipeline's extracted invoice against the generator's ground truth.

Processed: 36 succeeded, 0 failed, 36 attempted.

## Results — overall

### OCR quality

| Metric | Value |
|---|---|
| Character error rate (CER) | 45.0% (9166 errors / 20353 chars, 36/36 docs) |
| Word error rate (WER) | 70.5% (2111 errors / 2994 chars, 36/36 docs) |
| Digit error rate | 5.5% (275 errors / 4979 chars, 36/36 docs) |

### Field extraction

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 23.2% |
| Normalized field exact match (micro) | 34.5% |
| Field-level exact match (macro, mean over fields) | 23.2% |
| Normalized field exact match (macro) | 34.5% |
| Precision | 66.2% |
| Recall | 41.9% |
| F1 | 51.3% |

### Line items

| Metric | Value |
|---|---|
| Row-count match rate | 33.3% (12/36 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 8.2% |
| Cell accuracy — `description` | 29.0% |
| Cell accuracy — `quantity` | 0.0% |
| Cell accuracy — `tax` | 0.0% |
| Cell accuracy — `total` | 0.0% |
| Cell accuracy — `unit_price` | 12.1% |

### Arithmetic consistency

`subtotal + vat == total` held on 8/12 evaluable documents (66.7%); 24 document(s) had a missing amount and could not be evaluated.

### Performance

| Stage | N | p50 | p95 | mean | min | max |
|---|---|---|---|---|---|---|
| Total | 36 | 2,186 ms | 2,573 ms | 2,149 ms | 1,549 ms | 2,689 ms |
| OCR | 36 | 2,139 ms | 2,513 ms | 2,102 ms | 1,513 ms | 2,635 ms |
| Extraction | 36 | 24 ms | 38 ms | 25 ms | 14 ms | 46 ms |

### Confidence and calibration

**Confidence vs. correctness** (fields the system actually attempted):

- Mean confidence when correct: 0.744 (n=174)
- Mean confidence when incorrect: 0.563 (n=89)
- Gap (correct minus incorrect): 0.181 — positive and large is the healthy direction; near zero means confidence carries little information about correctness.

**Review flag quality** — recall is ranked above precision: a wrong field that is not flagged is the worst outcome for a reviewer.

- Review recall (of wrong fields, fraction flagged): 92.4%
- Review precision (of flagged fields, fraction actually wrong): 78.4%

**Expected calibration error (ECE): 0.149** (n=263, >= 200 required).

## Oracle OCR vs. real OCR — overall

Isolates extraction-rule quality from recognition quality: the left column runs the same extraction code on perfect (ground-truth) OCR input, so any gap between the columns is attributable to OCR, not to the rules.

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 34.5% | +65.5 pts |
| Field F1 | 100.0% | 51.3% | +48.7 pts |
| Line-item cell accuracy | 100.0% | 8.2% | +91.8 pts |
| Arithmetic consistency rate | 100.0% | 66.7% | +33.3 pts |

## Results — English

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 6.4% (381 errors / 5996 chars, 12/12 docs) |
| Word error rate (WER) | 40.1% (342 errors / 853 chars, 12/12 docs) |
| Digit error rate | 2.8% (46 errors / 1669 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 57.7% |
| Normalized field exact match (micro) | 84.5% |
| Field-level exact match (macro, mean over fields) | 57.7% |
| Normalized field exact match (macro) | 84.5% |
| Precision | 84.5% |
| Recall | 100.0% |
| F1 | 91.6% |

**Line items**

| Metric | Value |
|---|---|
| Row-count match rate | 100.0% (12/12 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 24.3% |
| Cell accuracy — `description` | 85.7% |
| Cell accuracy — `quantity` | 0.0% |
| Cell accuracy — `tax` | 0.0% |
| Cell accuracy — `total` | 0.0% |
| Cell accuracy — `unit_price` | 35.7% |

**Arithmetic:** `subtotal + vat == total` held on 8/12 evaluable documents (66.7%); 0 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 84.5% | +15.5 pts |
| Field F1 | 100.0% | 91.6% | +8.4 pts |
| Line-item cell accuracy | 100.0% | 24.3% | +75.7 pts |
| Arithmetic consistency rate | 100.0% | 66.7% | +33.3 pts |

## Results — Arabic

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 57.9% (3814 errors / 6588 chars, 12/12 docs) |
| Word error rate (WER) | 85.0% (776 errors / 913 chars, 12/12 docs) |
| Digit error rate | 6.1% (107 errors / 1741 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 4.2% |
| Normalized field exact match (micro) | 4.2% |
| Field-level exact match (macro, mean over fields) | 4.2% |
| Normalized field exact match (macro) | 4.2% |
| Precision | 24.1% |
| Recall | 4.8% |
| F1 | 8.0% |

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

**Arithmetic:** `subtotal + vat == total` held on 0/0 evaluable documents (n/a); 12 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 4.2% | +95.8 pts |
| Field F1 | 100.0% | 8.0% | +92.0 pts |
| Line-item cell accuracy | 100.0% | 0.0% | +100.0 pts |
| Arithmetic consistency rate | 100.0% | n/a | n/a |

## Results — Mixed

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 64.0% (4971 errors / 7769 chars, 12/12 docs) |
| Word error rate (WER) | 80.9% (993 errors / 1228 chars, 12/12 docs) |
| Digit error rate | 7.8% (122 errors / 1569 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 7.7% |
| Normalized field exact match (micro) | 14.9% |
| Field-level exact match (macro, mean over fields) | 7.7% |
| Normalized field exact match (macro) | 14.9% |
| Precision | 37.9% |
| Recall | 19.7% |
| F1 | 25.9% |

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

**Arithmetic:** `subtotal + vat == total` held on 0/0 evaluable documents (n/a); 12 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 14.9% | +85.1 pts |
| Field F1 | 100.0% | 25.9% | +74.1 pts |
| Line-item cell accuracy | 100.0% | 0.0% | +100.0 pts |
| Arithmetic consistency rate | 100.0% | n/a | n/a |

## Results by field (overall)

| Field | Docs | Exact match | Normalized match (accuracy) | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| `currency` | 36 | 69.4% | 69.4% | 69.4% | 100.0% | 82.0% |
| `customer_name` | 36 | 33.3% | 33.3% | 50.0% | 50.0% | 50.0% |
| `document_type` | 36 | 0.0% | 66.7% | 100.0% | 66.7% | 80.0% |
| `due_date` | 36 | 8.3% | 27.8% | 83.3% | 29.4% | 43.5% |
| `invoice_number` | 36 | 36.1% | 36.1% | 81.2% | 39.4% | 53.1% |
| `issue_date` | 36 | 5.6% | 33.3% | 85.7% | 35.3% | 50.0% |
| `payment_terms` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `purchase_order_number` | 36 | 0.0% | 0.0% | 0.0% | 0.0% | n/a |
| `subtotal` | 36 | 11.1% | 30.6% | 91.7% | 31.4% | 46.8% |
| `total_amount` | 36 | 16.7% | 27.8% | 83.3% | 29.4% | 43.5% |
| `vat_amount` | 36 | 16.7% | 30.6% | 91.7% | 31.4% | 46.8% |
| `vendor_address` | 36 | 27.8% | 27.8% | 58.8% | 34.5% | 43.5% |
| `vendor_name` | 36 | 33.3% | 33.3% | 33.3% | 100.0% | 50.0% |
| `vendor_tax_registration_number` | 36 | 33.3% | 33.3% | 50.0% | 50.0% | 50.0% |

## Representative failures

| Field | Document | Language | Expected | Predicted | Confidence | Flagged |
|---|---|---|---|---|---|---|
| `currency` | eval-en-001 | en | `SAR` | `USD` | 0.63 | yes |
| `currency` | eval-en-002 | en | `SAR` | `USD` | 0.72 | yes |
| `currency` | eval-en-007 | en | `SAR` | `USD` | 0.67 | yes |
| `customer_name` | eval-ar-000 | ar | `مؤسسة رياح الشمال` | `None` | 0.00 | yes |
| `customer_name` | eval-ar-001 | ar | `القابضة الكثبان الفضية` | `None` | 0.00 | yes |
| `customer_name` | eval-ar-002 | ar | `مجموعة الميناء الأزرق` | `None` | 0.00 | yes |
| `document_type` | eval-ar-000 | ar | `tax_invoice` | `unknown` | 0.00 | yes |
| `document_type` | eval-ar-001 | ar | `tax_invoice` | `unknown` | 0.00 | yes |
| `document_type` | eval-ar-002 | ar | `tax_invoice` | `unknown` | 0.00 | yes |
| `due_date` | eval-en-005 | en | `2026-03-08` | `None` | 0.20 | yes |
| `due_date` | eval-en-007 | en | `2026-08-31` | `None` | 0.16 | yes |
| `due_date` | eval-ar-000 | ar | `2026-04-13` | `None` | 0.00 | yes |
| `invoice_number` | eval-en-007 | en | `INV-2026-599240` | `1NV-2026-599240` | 0.54 | yes |
| `invoice_number` | eval-en-008 | en | `INV-2026-898565` | `1NV-2026-898565` | 0.54 | yes |
| `invoice_number` | eval-ar-000 | ar | `INV-2026-296984` | `None` | 0.00 | yes |
| `issue_date` | eval-ar-000 | ar | `2026-02-27` | `None` | 0.00 | yes |
| `issue_date` | eval-ar-001 | ar | `2026-10-16` | `None` | 0.00 | yes |
| `issue_date` | eval-ar-002 | ar | `2026-12-23` | `None` | 0.00 | yes |
| `line_items.description` | eval-en-001 | en | `Annual maintenance` | `Annual Iaintenance` | 0.50 | yes |
| `line_items.description` | eval-en-003 | en | `Annual maintenance` | `Annual Iaintenance` | 0.50 | yes |
| `line_items.description` | eval-en-006 | en | `Annual maintenance` | `Annual Iaintenance` | 0.50 | yes |
| `line_items.quantity` | eval-en-000 | en | `10` | `None` | 0.00 | yes |
| `line_items.quantity` | eval-en-000 | en | `1` | `None` | 0.00 | yes |
| `line_items.quantity` | eval-en-000 | en | `17` | `None` | 0.00 | yes |
| `line_items.tax` | eval-en-000 | en | `0.00` | `1300.00` | 0.81 | no |
| `line_items.tax` | eval-en-000 | en | `0.00` | `1395.50` | 0.49 | yes |
| `line_items.tax` | eval-en-000 | en | `0.00` | `None` | 0.46 | yes |
| `line_items.total` | eval-en-000 | en | `1300.00` | `None` | 0.00 | yes |
| `line_items.total` | eval-en-000 | en | `1395.50` | `None` | 0.00 | yes |
| `line_items.total` | eval-en-000 | en | `37315.00` | `None` | 0.00 | yes |
| `line_items.unit_price` | eval-en-000 | en | `130.00` | `10130.00` | 0.62 | yes |
| `line_items.unit_price` | eval-en-000 | en | `2195.00` | `172195.00` | 0.94 | no |
| `line_items.unit_price` | eval-en-001 | en | `1300.00` | `161300.00` | 0.81 | no |
| `payment_terms` | eval-ar-000 | ar | `صافي 45 يوم` | `None` | 0.00 | yes |
| `payment_terms` | eval-ar-001 | ar | `صافي 30 يوم` | `None` | 0.00 | yes |
| `payment_terms` | eval-ar-002 | ar | `صافي 60 يوم` | `None` | 0.00 | yes |
| `purchase_order_number` | eval-en-000 | en | `PO-2026-5243` | `P0-2026-5243` | 0.99 | no |
| `purchase_order_number` | eval-en-001 | en | `PO-2026-3110` | `P0-2026-3110` | 0.78 | no |
| `purchase_order_number` | eval-en-002 | en | `PO-2026-9139` | `P0-2026-9139` | 0.97 | no |
| `subtotal` | eval-en-007 | en | `69248.50` | `6924850` | 0.37 | yes |
| `subtotal` | eval-ar-000 | ar | `166009.50` | `None` | 0.00 | yes |
| `subtotal` | eval-ar-001 | ar | `163561.00` | `None` | 0.00 | yes |
| `total_amount` | eval-en-006 | en | `33744.38` | `3374438` | 0.48 | yes |
| `total_amount` | eval-en-008 | en | `24426.68` | `2442668` | 0.38 | yes |
| `total_amount` | eval-ar-000 | ar | `190910.93` | `None` | 0.00 | yes |
| `vat_amount` | eval-en-011 | en | `4733.45` | `473345` | 0.37 | yes |
| `vat_amount` | eval-ar-000 | ar | `24901.43` | `None` | 0.00 | yes |
| `vat_amount` | eval-ar-001 | ar | `24534.15` | `None` | 0.00 | yes |
| `vendor_address` | eval-en-002 | en | `99 Olaya Street, Dubai` | `99 Olaya Street Dubai` | 0.52 | yes |
| `vendor_address` | eval-en-003 | en | `46 Corniche Street, Riyadh` | `46 Corniche Street , Riyadh` | 0.64 | yes |
| `vendor_address` | eval-ar-000 | ar | `طريق الملك فهد، أبوظبي` | `شاشاشاشاش` | 0.59 | yes |
| `vendor_name` | eval-ar-000 | ar | `خط الأرز الصناعية` | `شاشاشا` | 0.76 | no |
| `vendor_name` | eval-ar-001 | ar | `خط الأرز الصناعية` | `شاشاشاشاش` | 0.66 | yes |
| `vendor_name` | eval-ar-002 | ar | `قمة الصحراء للحلول` | `شاشاشاشاش` | 0.66 | yes |
| `vendor_tax_registration_number` | eval-ar-000 | ar | `336916494971273` | `None` | 0.00 | yes |
| `vendor_tax_registration_number` | eval-ar-001 | ar | `331870885450073` | `None` | 0.00 | yes |
| `vendor_tax_registration_number` | eval-ar-002 | ar | `326141838617593` | `None` | 0.00 | yes |

Showing 57 of 899 recorded mismatches (up to 3 per field). The complete list, including every line-item cell mismatch, is in `failures.json`.

## Limitations

- Synthetic corpus only. These numbers measure the system against its own renderer and do not predict accuracy on real-world scanned invoices - no public Arabic invoice dataset with field-level ground truth exists (docs/data-strategy.md).
- The evaluation typeface (Scheherazade New) is held out from the three development fonts, but it is a single font, not a representative sample of typefaces - 'held out' here means 'not used during development,' not broad font coverage.
- Documents are undegraded: no rotation, blur, compression artefacts, or perspective distortion. Real scans are noisier than this corpus.
- A document where either the oracle or the real pipeline run raised an exception is excluded entirely from every metric, not partially scored. See document_failures for the full list; their exclusion changes denominators and is not hidden by padding them back in.

- No documents failed entirely; all attempted documents contributed to every metric above.

## Reproduce this evaluation

```bash
python -m evaluation.run --provider easyocr --device cuda
```
