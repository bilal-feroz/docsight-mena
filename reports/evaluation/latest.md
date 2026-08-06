# DocSight MENA — Evaluation Report

**This report measures the real pipeline (rendering, orientation correction, easyocr OCR, normalization, rule-based field extraction) against a synthetic, held-out-font corpus. It is not a measurement of real-world accuracy.** See Limitations.

- Run ID: `01KZ95ZMW3WQF7AA1SNRHVKAKX`
- Generated: 2026-08-05T14:42:03.267335+00:00
- Git commit: `35342fd49b0ce94811a82280d46e8e83b7db1856`
- Wall time: 107.8 s for 36 attempted documents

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

- Corpus version: `eval-corpus-v2`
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
| Character error rate (CER) | 12.8% (2596 errors / 20353 chars, 36/36 docs) |
| Word error rate (WER) | 39.1% (1172 errors / 2994 chars, 36/36 docs) |
| Digit error rate | 9.4% (466 errors / 4979 chars, 36/36 docs) |

### Field extraction

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 51.6% |
| Normalized field exact match (micro) | 75.2% |
| Field-level exact match (macro, mean over fields) | 51.6% |
| Normalized field exact match (macro) | 75.2% |
| Precision | 78.5% |
| Recall | 94.8% |
| F1 | 85.8% |

### Line items

| Metric | Value |
|---|---|
| Row-count match rate | 94.4% (34/36 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 64.0% |
| Cell accuracy — `description` | 70.2% |
| Cell accuracy — `quantity` | 33.9% |
| Cell accuracy — `tax` | 72.6% |
| Cell accuracy — `total` | 75.0% |
| Cell accuracy — `unit_price` | 68.5% |

### Arithmetic consistency

`subtotal + vat == total` held on 12/36 evaluable documents (33.3%); 0 document(s) had a missing amount and could not be evaluated.

### Performance

| Stage | N | p50 | p95 | mean | min | max |
|---|---|---|---|---|---|---|
| Total | 36 | 2,489 ms | 2,976 ms | 2,488 ms | 1,997 ms | 3,104 ms |
| OCR | 36 | 2,384 ms | 2,839 ms | 2,388 ms | 1,927 ms | 3,027 ms |
| Extraction | 36 | 78 ms | 104 ms | 77 ms | 47 ms | 115 ms |

### Confidence and calibration

**Confidence vs. correctness** (fields the system actually attempted):

- Mean confidence when correct: 0.745 (n=379)
- Mean confidence when incorrect: 0.483 (n=104)
- Gap (correct minus incorrect): 0.262 — positive and large is the healthy direction; near zero means confidence carries little information about correctness.

**Review flag quality** — recall is ranked above precision: a wrong field that is not flagged is the worst outcome for a reviewer.

- Review recall (of wrong fields, fraction flagged): 86.4%
- Review precision (of flagged fields, fraction actually wrong): 36.7%

**Expected calibration error (ECE): 0.114** (n=483, >= 200 required).

## Oracle OCR vs. real OCR — overall

Isolates extraction-rule quality from recognition quality: the left column runs the same extraction code on perfect (ground-truth) OCR input, so any gap between the columns is attributable to OCR, not to the rules.

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 75.2% | +24.8 pts |
| Field F1 | 100.0% | 85.8% | +14.2 pts |
| Line-item cell accuracy | 100.0% | 64.0% | +36.0 pts |
| Arithmetic consistency rate | 100.0% | 33.3% | +66.7 pts |

## Results — English

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 4.8% (290 errors / 5996 chars, 12/12 docs) |
| Word error rate (WER) | 26.6% (227 errors / 853 chars, 12/12 docs) |
| Digit error rate | 5.3% (88 errors / 1669 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 63.7% |
| Normalized field exact match (micro) | 88.1% |
| Field-level exact match (macro, mean over fields) | 63.7% |
| Normalized field exact match (macro) | 88.1% |
| Precision | 88.1% |
| Recall | 100.0% |
| F1 | 93.7% |

**Line items**

| Metric | Value |
|---|---|
| Row-count match rate | 100.0% (12/12 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 56.7% |
| Cell accuracy — `description` | 88.1% |
| Cell accuracy — `quantity` | 0.0% |
| Cell accuracy — `tax` | 78.6% |
| Cell accuracy — `total` | 81.0% |
| Cell accuracy — `unit_price` | 35.7% |

**Arithmetic:** `subtotal + vat == total` held on 7/12 evaluable documents (58.3%); 0 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 88.1% | +11.9 pts |
| Field F1 | 100.0% | 93.7% | +6.3 pts |
| Line-item cell accuracy | 100.0% | 56.7% | +43.3 pts |
| Arithmetic consistency rate | 100.0% | 58.3% | +41.7 pts |

## Results — Arabic

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 12.9% (849 errors / 6588 chars, 12/12 docs) |
| Word error rate (WER) | 41.1% (375 errors / 913 chars, 12/12 docs) |
| Digit error rate | 10.2% (177 errors / 1741 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 46.4% |
| Normalized field exact match (micro) | 70.8% |
| Field-level exact match (macro, mean over fields) | 46.4% |
| Normalized field exact match (macro) | 70.8% |
| Precision | 74.8% |
| Recall | 93.0% |
| F1 | 82.9% |

**Line items**

| Metric | Value |
|---|---|
| Row-count match rate | 91.7% (11/12 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 67.3% |
| Cell accuracy — `description` | 63.6% |
| Cell accuracy — `quantity` | 52.3% |
| Cell accuracy — `tax` | 70.5% |
| Cell accuracy — `total` | 68.2% |
| Cell accuracy — `unit_price` | 81.8% |

**Arithmetic:** `subtotal + vat == total` held on 5/12 evaluable documents (41.7%); 0 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 70.8% | +29.2 pts |
| Field F1 | 100.0% | 82.9% | +17.1 pts |
| Line-item cell accuracy | 100.0% | 67.3% | +32.7 pts |
| Arithmetic consistency rate | 100.0% | 41.7% | +58.3 pts |

## Results — Mixed

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 18.8% (1457 errors / 7769 chars, 12/12 docs) |
| Word error rate (WER) | 46.4% (570 errors / 1228 chars, 12/12 docs) |
| Digit error rate | 12.8% (201 errors / 1569 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 44.6% |
| Normalized field exact match (micro) | 66.7% |
| Field-level exact match (macro, mean over fields) | 44.6% |
| Normalized field exact match (macro) | 66.7% |
| Precision | 71.8% |
| Recall | 90.3% |
| F1 | 80.0% |

**Line items**

| Metric | Value |
|---|---|
| Row-count match rate | 91.7% (11/12 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 68.4% |
| Cell accuracy — `description` | 57.9% |
| Cell accuracy — `quantity` | 50.0% |
| Cell accuracy — `tax` | 68.4% |
| Cell accuracy — `total` | 76.3% |
| Cell accuracy — `unit_price` | 89.5% |

**Arithmetic:** `subtotal + vat == total` held on 0/12 evaluable documents (0.0%); 0 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 66.7% | +33.3 pts |
| Field F1 | 100.0% | 80.0% | +20.0 pts |
| Line-item cell accuracy | 100.0% | 68.4% | +31.6 pts |
| Arithmetic consistency rate | 100.0% | 0.0% | +100.0 pts |

## Results by field (overall)

| Field | Docs | Exact match | Normalized match (accuracy) | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| `currency` | 36 | 66.7% | 66.7% | 66.7% | 100.0% | 80.0% |
| `customer_name` | 36 | 94.4% | 94.4% | 94.4% | 100.0% | 97.1% |
| `document_type` | 36 | 0.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| `due_date` | 36 | 25.0% | 55.6% | 55.6% | 100.0% | 71.4% |
| `invoice_number` | 36 | 27.8% | 97.2% | 100.0% | 97.2% | 98.6% |
| `issue_date` | 36 | 19.4% | 100.0% | 100.0% | 100.0% | 100.0% |
| `payment_terms` | 36 | 77.8% | 77.8% | 77.8% | 100.0% | 87.5% |
| `purchase_order_number` | 36 | 0.0% | 44.4% | 100.0% | 44.4% | 61.5% |
| `subtotal` | 36 | 91.7% | 94.4% | 94.4% | 100.0% | 97.1% |
| `total_amount` | 36 | 80.6% | 83.3% | 83.3% | 100.0% | 90.9% |
| `vat_amount` | 36 | 50.0% | 50.0% | 50.0% | 100.0% | 66.7% |
| `vendor_address` | 36 | 11.1% | 11.1% | 11.1% | 100.0% | 20.0% |
| `vendor_name` | 36 | 77.8% | 77.8% | 77.8% | 100.0% | 87.5% |
| `vendor_tax_registration_number` | 36 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

## Representative failures

| Field | Document | Language | Expected | Predicted | Confidence | Flagged |
|---|---|---|---|---|---|---|
| `currency` | eval-en-001 | en | `SAR` | `USD` | 0.85 | no |
| `currency` | eval-en-002 | en | `SAR` | `USD` | 0.76 | no |
| `currency` | eval-en-007 | en | `SAR` | `USD` | 0.90 | no |
| `customer_name` | eval-ar-001 | ar | `القابضة الكثبان الفضية` | `القابضة الكثبا الفضية` | 0.53 | yes |
| `customer_name` | eval-ar-010 | ar | `مجموعة الميناء الأزرق` | `مجموعة المينا _ الأزرق` | 0.75 | yes |
| `due_date` | eval-ar-001 | ar | `2026-12-15` | `2026-10-16` | 0.48 | yes |
| `due_date` | eval-ar-002 | ar | `2027-01-22` | `2026-12-23` | 0.77 | no |
| `due_date` | eval-ar-004 | ar | `2026-08-24` | `2026-07-25` | 0.75 | no |
| `invoice_number` | eval-ar-008 | ar | `INV-2026-479690` | `None` | 0.00 | yes |
| `line_items.description` | eval-en-003 | en | `Annual maintenance` | `Annual Inaintenance` | 0.75 | yes |
| `line_items.description` | eval-en-006 | en | `Annual maintenance` | `Annual Inaintenance` | 0.75 | yes |
| `line_items.description` | eval-en-008 | en | `Annual maintenance` | `Annual Inaintenance` | 0.75 | yes |
| `line_items.quantity` | eval-en-000 | en | `10` | `None` | 0.00 | yes |
| `line_items.quantity` | eval-en-000 | en | `1` | `None` | 0.00 | yes |
| `line_items.quantity` | eval-en-000 | en | `17` | `None` | 0.00 | yes |
| `line_items.tax` | eval-en-000 | en | `0.00` | `55.5` | 0.45 | yes |
| `line_items.tax` | eval-en-000 | en | `0.00` | `55.5` | 0.45 | yes |
| `line_items.tax` | eval-en-001 | en | `9826.88` | `982688` | 0.87 | no |
| `line_items.total` | eval-en-002 | en | `81427.50` | `8142750` | 0.99 | no |
| `line_items.total` | eval-en-002 | en | `1784.00` | `178400` | 0.60 | yes |
| `line_items.total` | eval-en-003 | en | `12430.00` | `1243000` | 0.97 | no |
| `line_items.unit_price` | eval-en-000 | en | `130.00` | `10130.00` | 0.99 | no |
| `line_items.unit_price` | eval-en-000 | en | `2195.00` | `172195.00` | 0.77 | no |
| `line_items.unit_price` | eval-en-001 | en | `1300.00` | `161300.00` | 1.00 | no |
| `payment_terms` | eval-en-004 | en | `Due on receipt` | `Due on receint` | 0.85 | no |
| `payment_terms` | eval-en-005 | en | `Due on receipt` | `Due on receint` | 0.85 | no |
| `payment_terms` | eval-en-007 | en | `Due on receipt` | `Due on receint` | 0.85 | no |
| `purchase_order_number` | eval-ar-000 | ar | `PO-2026-9128` | `None` | 0.00 | yes |
| `purchase_order_number` | eval-ar-002 | ar | `PO-2026-9095` | `None` | 0.00 | yes |
| `purchase_order_number` | eval-ar-004 | ar | `PO-2026-9858` | `None` | 0.00 | yes |
| `subtotal` | eval-mixed-009 | mixed | `108475.00` | `10847500` | 0.35 | yes |
| `subtotal` | eval-mixed-010 | mixed | `54415.00` | `5441500` | 0.52 | yes |
| `total_amount` | eval-en-008 | en | `24426.68` | `2442668` | 0.48 | yes |
| `total_amount` | eval-ar-001 | ar | `188095.15` | `163561.00` | 0.45 | yes |
| `total_amount` | eval-ar-002 | ar | `85451.90` | `74306.00` | 0.39 | yes |
| `vat_amount` | eval-en-000 | en | `0.00` | `55.5` | 0.12 | yes |
| `vat_amount` | eval-en-004 | en | `0.00` | `55.5` | 0.12 | yes |
| `vat_amount` | eval-en-005 | en | `0.00` | `55.5` | 0.12 | yes |
| `vendor_address` | eval-en-000 | en | `367 Sheikh Zayed Road, Dubai` | `367 Sheikh Zayed Road  Dubai` | 0.49 | yes |
| `vendor_address` | eval-en-001 | en | `248 King Fahd Road, Jeddah` | `248 King Fahd Road Jeddah` | 0.45 | yes |
| `vendor_address` | eval-en-002 | en | `99 Olaya Street, Dubai` | `99 Olaya Street  Dubai` | 0.71 | yes |
| `vendor_name` | eval-ar-004 | ar | `النور للتجارة ذ.م.م` | `النور للتجارة ذ .م ٠م` | 0.17 | yes |
| `vendor_name` | eval-ar-006 | ar | `النور للتجارة ذ.م.م` | `النور للتجارة ذ م .م` | 0.20 | yes |
| `vendor_name` | eval-ar-007 | ar | `النور للتجارة ذ.م.م` | `النور للتجارة ذم م` | 0.79 | no |

Showing 44 of 348 recorded mismatches (up to 3 per field). The complete list, including every line-item cell mismatch, is in `failures.json`.

## Limitations

- Metrics published from corpus version eval-corpus-v1 are INVALID for Arabic and mixed-language documents and must not be compared against these. v1 rendered Arabic as Presentation Forms, which the evaluation font does not encode, so its Arabic pages contained only .notdef boxes and both providers read those boxes correctly (reports/evaluation/rendering-corpus-migration.md). v1 English numbers are also not directly comparable: 0 of 36 v1 pages are byte-identical to v2, verified by hashing both corpora.
- Correct rendering makes the Arabic numbers meaningful, not general. No real-world Arabic invoice performance has been measured and none can be inferred from these results.
- Synthetic corpus only. These numbers measure the system against its own renderer and do not predict accuracy on real-world scanned invoices - no public Arabic invoice dataset with field-level ground truth exists (docs/data-strategy.md).
- The evaluation typeface (Scheherazade New) is held out from the three development fonts, but it is a single font, not a representative sample of typefaces - 'held out' here means 'not used during development,' not broad font coverage.
- Documents are undegraded: no rotation, blur, compression artefacts, or perspective distortion. Real scans are noisier than this corpus.
- A document where either the oracle or the real pipeline run raised an exception is excluded entirely from every metric, not partially scored. See document_failures for the full list; their exclusion changes denominators and is not hidden by padding them back in.

- No documents failed entirely; all attempted documents contributed to every metric above.

## Reproduce this evaluation

```bash
python -m evaluation.run --provider easyocr --device cuda
```
