# DocSight MENA — Evaluation Report

**This report measures the real pipeline (rendering, orientation correction, rapidocr OCR, normalization, rule-based field extraction) against a synthetic, held-out-font corpus. It is not a measurement of real-world accuracy.** See Limitations.

- Run ID: `01KZ8CDXZPBKE77CH4V4H1MMKB`
- Generated: 2026-08-05T07:15:28.374171+00:00
- Git commit: `6cec0a0600b4b95b4a1b3a39808c7a15c75a1dfe`
- Wall time: 59.8 s for 36 attempted documents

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
- Held-out fonts: True — Scheherazade New
- Seeds: `en` [10000, 10001, 10002, 10003, 10004, 10005, 10006, 10007, 10008, 10009, 10010, 10011], `ar` [20000, 20001, 20002, 20003, 20004, 20005, 20006, 20007, 20008, 20009, 20010, 20011], `mixed` [30000, 30001, 30002, 30003, 30004, 30005, 30006, 30007, 30008, 30009, 30010, 30011]

## Methodology

Every document is run through the real production pipeline (`docsight.pipeline.run_pipeline`) **twice**: once with the `oracle` provider, which replays the generator's own ground-truth tokens (used as the reference OCR transcript and as an extraction-quality baseline with recognition held perfect), and once with the real provider under test (`rapidocr`). A document where either run raises an exception is excluded from every metric and recorded in `document_failures` — never partially scored, never silently dropped.

OCR text metrics compare the real transcript against the oracle-assembled reference; both are built by the identical reading-order logic (`docsight.text.reading_order.assemble_lines`), so a WER difference reflects real OCR behaviour, not two different ordering algorithms. Extraction metrics compare the real pipeline's extracted invoice against the generator's ground truth.

Processed: 36 succeeded, 0 failed, 36 attempted.

## Results — overall

### OCR quality

| Metric | Value |
|---|---|
| Character error rate (CER) | 52.8% (10737 errors / 20353 chars, 36/36 docs) |
| Word error rate (WER) | 60.2% (1801 errors / 2994 chars, 36/36 docs) |
| Digit error rate | 29.4% (1463 errors / 4979 chars, 36/36 docs) |

### Field extraction

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 33.1% |
| Normalized field exact match (micro) | 36.1% |
| Field-level exact match (macro, mean over fields) | 33.1% |
| Normalized field exact match (macro) | 36.1% |
| Precision | 75.5% |
| Recall | 40.9% |
| F1 | 53.1% |

### Line items

| Metric | Value |
|---|---|
| Row-count match rate | 33.3% (12/36 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 32.6% |
| Cell accuracy — `description` | 27.4% |
| Cell accuracy — `quantity` | 33.9% |
| Cell accuracy — `tax` | 33.9% |
| Cell accuracy — `total` | 33.9% |
| Cell accuracy — `unit_price` | 33.9% |

### Arithmetic consistency

`subtotal + vat == total` held on 12/12 evaluable documents (100.0%); 24 document(s) had a missing amount and could not be evaluated.

### Performance

| Stage | N | p50 | p95 | mean | min | max |
|---|---|---|---|---|---|---|
| Total | 36 | 1,456 ms | 1,702 ms | 1,390 ms | 950 ms | 1,784 ms |
| OCR | 36 | 1,411 ms | 1,647 ms | 1,333 ms | 885 ms | 1,734 ms |
| Extraction | 36 | 31 ms | 58 ms | 35 ms | 15 ms | 66 ms |

### Confidence and calibration

**Confidence vs. correctness** (fields the system actually attempted):

- Mean confidence when correct: 0.941 (n=182)
- Mean confidence when incorrect: 0.619 (n=59)
- Gap (correct minus incorrect): 0.322 — positive and large is the healthy direction; near zero means confidence carries little information about correctness.

**Review flag quality** — recall is ranked above precision: a wrong field that is not flagged is the worst outcome for a reviewer.

- Review recall (of wrong fields, fraction flagged): 96.6%
- Review precision (of flagged fields, fraction actually wrong): 95.4%

**Expected calibration error (ECE): 0.134** (n=241, >= 200 required).

## Oracle OCR vs. real OCR — overall

Isolates extraction-rule quality from recognition quality: the left column runs the same extraction code on perfect (ground-truth) OCR input, so any gap between the columns is attributable to OCR, not to the rules.

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 36.1% | +63.9 pts |
| Field F1 | 100.0% | 53.1% | +46.9 pts |
| Line-item cell accuracy | 100.0% | 32.6% | +67.4 pts |
| Arithmetic consistency rate | 100.0% | 100.0% | +0.0 pts |

## Results — English

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 0.5% (28 errors / 5996 chars, 12/12 docs) |
| Word error rate (WER) | 4.8% (41 errors / 853 chars, 12/12 docs) |
| Digit error rate | 0.0% (0 errors / 1669 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 85.1% |
| Normalized field exact match (micro) | 92.3% |
| Field-level exact match (macro, mean over fields) | 85.1% |
| Normalized field exact match (macro) | 92.3% |
| Precision | 92.3% |
| Recall | 100.0% |
| F1 | 96.0% |

**Line items**

| Metric | Value |
|---|---|
| Row-count match rate | 100.0% (12/12 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 96.2% |
| Cell accuracy — `description` | 81.0% |
| Cell accuracy — `quantity` | 100.0% |
| Cell accuracy — `tax` | 100.0% |
| Cell accuracy — `total` | 100.0% |
| Cell accuracy — `unit_price` | 100.0% |

**Arithmetic:** `subtotal + vat == total` held on 12/12 evaluable documents (100.0%); 0 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 92.3% | +7.7 pts |
| Field F1 | 100.0% | 96.0% | +4.0 pts |
| Line-item cell accuracy | 100.0% | 96.2% | +3.8 pts |
| Arithmetic consistency rate | 100.0% | 100.0% | +0.0 pts |

## Results — Arabic

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 70.2% (4626 errors / 6588 chars, 12/12 docs) |
| Word error rate (WER) | 77.0% (703 errors / 913 chars, 12/12 docs) |
| Digit error rate | 40.0% (697 errors / 1741 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 7.1% |
| Normalized field exact match (micro) | 7.1% |
| Field-level exact match (macro, mean over fields) | 7.1% |
| Normalized field exact match (macro) | 7.1% |
| Precision | 33.3% |
| Recall | 8.3% |
| F1 | 13.3% |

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
| Field exact match (normalized, micro) | 100.0% | 7.1% | +92.9 pts |
| Field F1 | 100.0% | 13.3% | +86.7 pts |
| Line-item cell accuracy | 100.0% | 0.0% | +100.0 pts |
| Arithmetic consistency rate | 100.0% | n/a | n/a |

## Results — Mixed

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 78.3% (6083 errors / 7769 chars, 12/12 docs) |
| Word error rate (WER) | 86.1% (1057 errors / 1228 chars, 12/12 docs) |
| Digit error rate | 48.8% (766 errors / 1569 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 7.1% |
| Normalized field exact match (micro) | 8.9% |
| Field-level exact match (macro, mean over fields) | 7.1% |
| Normalized field exact match (macro) | 8.9% |
| Precision | 40.5% |
| Recall | 10.3% |
| F1 | 16.4% |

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
| Field exact match (normalized, micro) | 100.0% | 8.9% | +91.1 pts |
| Field F1 | 100.0% | 16.4% | +83.6 pts |
| Line-item cell accuracy | 100.0% | 0.0% | +100.0 pts |
| Arithmetic consistency rate | 100.0% | n/a | n/a |

## Results by field (overall)

| Field | Docs | Exact match | Normalized match (accuracy) | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| `currency` | 36 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| `customer_name` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `document_type` | 36 | 0.0% | 41.7% | 100.0% | 41.7% | 58.8% |
| `due_date` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `invoice_number` | 36 | 19.4% | 19.4% | 58.3% | 22.6% | 32.6% |
| `issue_date` | 36 | 16.7% | 16.7% | 50.0% | 20.0% | 28.6% |
| `payment_terms` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `purchase_order_number` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `subtotal` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `total_amount` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `vat_amount` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `vendor_address` | 36 | 27.8% | 27.8% | 28.6% | 90.9% | 43.5% |
| `vendor_name` | 36 | 33.3% | 33.3% | 34.3% | 92.3% | 50.0% |
| `vendor_tax_registration_number` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |

## Representative failures

| Field | Document | Language | Expected | Predicted | Confidence | Flagged |
|---|---|---|---|---|---|---|
| `customer_name` | eval-ar-000 | ar | `مؤسسة رياح الشمال` | `None` | 0.00 | yes |
| `customer_name` | eval-ar-001 | ar | `القابضة الكثبان الفضية` | `None` | 0.00 | yes |
| `customer_name` | eval-ar-002 | ar | `مجموعة الميناء الأزرق` | `None` | 0.00 | yes |
| `document_type` | eval-ar-000 | ar | `tax_invoice` | `unknown` | 0.00 | yes |
| `document_type` | eval-ar-001 | ar | `tax_invoice` | `unknown` | 0.00 | yes |
| `document_type` | eval-ar-002 | ar | `tax_invoice` | `unknown` | 0.00 | yes |
| `due_date` | eval-ar-000 | ar | `2026-04-13` | `None` | 0.00 | yes |
| `due_date` | eval-ar-001 | ar | `2026-12-15` | `None` | 0.00 | yes |
| `due_date` | eval-ar-002 | ar | `2027-01-22` | `None` | 0.00 | yes |
| `invoice_number` | eval-en-003 | en | `INV-2026-322582` | `No.:INV-2026-322582` | 0.82 | no |
| `invoice_number` | eval-en-006 | en | `INV-2026-411550` | `No.:INV-2026-411550` | 0.82 | no |
| `invoice_number` | eval-en-007 | en | `INV-2026-599240` | `No.:INV-2026-599240` | 0.82 | no |
| `issue_date` | eval-en-000 | en | `2026-05-14` | `2026-06-28` | 1.00 | no |
| `issue_date` | eval-en-003 | en | `2026-06-05` | `2026-08-04` | 1.00 | no |
| `issue_date` | eval-en-005 | en | `2026-01-22` | `2026-03-08` | 1.00 | no |
| `line_items.description` | eval-en-001 | en | `Annual maintenance` | `Anmual maintenance` | 1.00 | no |
| `line_items.description` | eval-en-003 | en | `Transport charges` | `Transport char ges` | 1.00 | no |
| `line_items.description` | eval-en-003 | en | `Annual maintenance` | `Anmual maintenance` | 1.00 | no |
| `line_items.quantity` | eval-ar-000 | ar | `21` | `None` | 0.00 | no |
| `line_items.quantity` | eval-ar-000 | ar | `25` | `None` | 0.00 | no |
| `line_items.quantity` | eval-ar-000 | ar | `21` | `None` | 0.00 | no |
| `line_items.tax` | eval-ar-000 | ar | `281.93` | `None` | 0.00 | no |
| `line_items.tax` | eval-ar-000 | ar | `7471.88` | `None` | 0.00 | no |
| `line_items.tax` | eval-ar-000 | ar | `8142.75` | `None` | 0.00 | no |
| `line_items.total` | eval-ar-000 | ar | `1879.50` | `None` | 0.00 | no |
| `line_items.total` | eval-ar-000 | ar | `49812.50` | `None` | 0.00 | no |
| `line_items.total` | eval-ar-000 | ar | `54285.00` | `None` | 0.00 | no |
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
| `total_amount` | eval-ar-000 | ar | `190910.93` | `None` | 0.00 | yes |
| `total_amount` | eval-ar-001 | ar | `188095.15` | `None` | 0.00 | yes |
| `total_amount` | eval-ar-002 | ar | `85451.90` | `None` | 0.00 | yes |
| `vat_amount` | eval-ar-000 | ar | `24901.43` | `None` | 0.00 | yes |
| `vat_amount` | eval-ar-001 | ar | `24534.15` | `None` | 0.00 | yes |
| `vat_amount` | eval-ar-002 | ar | `11145.90` | `None` | 0.00 | yes |
| `vendor_address` | eval-en-008 | en | `328 Al Wasl Road, Sharjah` | `328 AI Wasl Road, Sharjah` | 0.57 | yes |
| `vendor_address` | eval-en-011 | en | `317 Al Wasl Road, Sharjah` | `317 AI Wasl Road, Sharjah` | 0.71 | yes |
| `vendor_address` | eval-ar-000 | ar | `طريق الملك فهد، أبوظبي` | `شششششش ششش` | 0.61 | yes |
| `vendor_name` | eval-ar-000 | ar | `خط الأرز الصناعية` | `شششششش` | 0.57 | yes |
| `vendor_name` | eval-ar-001 | ar | `خط الأرز الصناعية` | `شششش شششششش، ششش ششش` | 0.63 | yes |
| `vendor_name` | eval-ar-002 | ar | `قمة الصحراء للحلول` | `شششششششش` | 0.57 | yes |
| `vendor_tax_registration_number` | eval-ar-000 | ar | `336916494971273` | `None` | 0.00 | yes |
| `vendor_tax_registration_number` | eval-ar-001 | ar | `331870885450073` | `None` | 0.00 | yes |
| `vendor_tax_registration_number` | eval-ar-002 | ar | `326141838617593` | `None` | 0.00 | yes |

Showing 54 of 740 recorded mismatches (up to 3 per field). The complete list, including every line-item cell mismatch, is in `failures.json`.

## Limitations

- Synthetic corpus only. These numbers measure the system against its own renderer and do not predict accuracy on real-world scanned invoices - no public Arabic invoice dataset with field-level ground truth exists (docs/data-strategy.md).
- The evaluation typeface (Scheherazade New) is held out from the three development fonts, but it is a single font, not a representative sample of typefaces - 'held out' here means 'not used during development,' not broad font coverage.
- Documents are undegraded: no rotation, blur, compression artefacts, or perspective distortion. Real scans are noisier than this corpus.
- A document where either the oracle or the real pipeline run raised an exception is excluded entirely from every metric, not partially scored. See document_failures for the full list; their exclusion changes denominators and is not hidden by padding them back in.

- No documents failed entirely; all attempted documents contributed to every metric above.

## Reproduce this evaluation

```bash
python -m evaluation.run --provider rapidocr --device cpu
```
