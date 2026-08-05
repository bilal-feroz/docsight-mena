# DocSight MENA — Evaluation Report

**This report measures the real pipeline (rendering, orientation correction, rapidocr OCR, normalization, rule-based field extraction) against a synthetic, held-out-font corpus. It is not a measurement of real-world accuracy.** See Limitations.

- Run ID: `01KZ8G7QF99CEWXAYA3NGYQZQ9`
- Generated: 2026-08-05T08:21:59.401078+00:00
- Git commit: `2f6c47573d239b0d364904b99e2f3cccdae14a3e`
- Wall time: 42.5 s for 36 attempted documents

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

- Corpus version: `eval-corpus-v2`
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
| Character error rate (CER) | 31.4% (6397 errors / 20353 chars, 36/36 docs) |
| Word error rate (WER) | 40.1% (1200 errors / 2994 chars, 36/36 docs) |
| Digit error rate | 23.4% (1167 errors / 4979 chars, 36/36 docs) |

### Field extraction

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 41.7% |
| Normalized field exact match (micro) | 48.8% |
| Field-level exact match (macro, mean over fields) | 41.7% |
| Normalized field exact match (macro) | 48.8% |
| Precision | 78.3% |
| Recall | 56.4% |
| F1 | 65.6% |

### Line items

| Metric | Value |
|---|---|
| Row-count match rate | 27.8% (10/36 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 28.9% |
| Cell accuracy — `description` | 28.2% |
| Cell accuracy — `quantity` | 29.0% |
| Cell accuracy — `tax` | 29.0% |
| Cell accuracy — `total` | 29.0% |
| Cell accuracy — `unit_price` | 29.0% |

### Arithmetic consistency

`subtotal + vat == total` held on 11/11 evaluable documents (100.0%); 25 document(s) had a missing amount and could not be evaluated.

### Performance

| Stage | N | p50 | p95 | mean | min | max |
|---|---|---|---|---|---|---|
| Total | 36 | 963 ms | 1,103 ms | 972 ms | 815 ms | 1,149 ms |
| OCR | 36 | 924 ms | 1,063 ms | 932 ms | 779 ms | 1,103 ms |
| Extraction | 36 | 21 ms | 38 ms | 24 ms | 14 ms | 40 ms |

### Confidence and calibration

**Confidence vs. correctness** (fields the system actually attempted):

- Mean confidence when correct: 0.960 (n=246)
- Mean confidence when incorrect: 0.756 (n=68)
- Gap (correct minus incorrect): 0.203 — positive and large is the healthy direction; near zero means confidence carries little information about correctness.

**Review flag quality** — recall is ranked above precision: a wrong field that is not flagged is the worst outcome for a reviewer.

- Review recall (of wrong fields, fraction flagged): 81.8%
- Review precision (of flagged fields, fraction actually wrong): 95.9%

**Expected calibration error (ECE): 0.132** (n=314, >= 200 required).

## Oracle OCR vs. real OCR — overall

Isolates extraction-rule quality from recognition quality: the left column runs the same extraction code on perfect (ground-truth) OCR input, so any gap between the columns is attributable to OCR, not to the rules.

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 48.8% | +51.2 pts |
| Field F1 | 100.0% | 65.6% | +34.4 pts |
| Line-item cell accuracy | 100.0% | 28.9% | +71.1 pts |
| Arithmetic consistency rate | 100.0% | 100.0% | +0.0 pts |

## Results — English

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 0.5% (27 errors / 5996 chars, 12/12 docs) |
| Word error rate (WER) | 3.3% (28 errors / 853 chars, 12/12 docs) |
| Digit error rate | 0.1% (1 errors / 1669 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 83.9% |
| Normalized field exact match (micro) | 91.1% |
| Field-level exact match (macro, mean over fields) | 83.9% |
| Normalized field exact match (macro) | 91.1% |
| Precision | 92.2% |
| Recall | 98.7% |
| F1 | 95.3% |

**Line items**

| Metric | Value |
|---|---|
| Row-count match rate | 83.3% (10/12 docs) |
| Spurious rows (extra, unmatched) | 0 |
| Cell accuracy (pooled) | 85.2% |
| Cell accuracy — `description` | 83.3% |
| Cell accuracy — `quantity` | 85.7% |
| Cell accuracy — `tax` | 85.7% |
| Cell accuracy — `total` | 85.7% |
| Cell accuracy — `unit_price` | 85.7% |

**Arithmetic:** `subtotal + vat == total` held on 10/10 evaluable documents (100.0%); 2 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 91.1% | +8.9 pts |
| Field F1 | 100.0% | 95.3% | +4.7 pts |
| Line-item cell accuracy | 100.0% | 85.2% | +14.8 pts |
| Arithmetic consistency rate | 100.0% | 100.0% | +0.0 pts |

## Results — Arabic

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 39.0% (2572 errors / 6588 chars, 12/12 docs) |
| Word error rate (WER) | 45.7% (417 errors / 913 chars, 12/12 docs) |
| Digit error rate | 33.2% (578 errors / 1741 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 18.5% |
| Normalized field exact match (micro) | 25.6% |
| Field-level exact match (macro, mean over fields) | 18.5% |
| Normalized field exact match (macro) | 25.6% |
| Precision | 59.7% |
| Recall | 30.9% |
| F1 | 40.8% |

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
| Field exact match (normalized, micro) | 100.0% | 25.6% | +74.4 pts |
| Field F1 | 100.0% | 40.8% | +59.2 pts |
| Line-item cell accuracy | 100.0% | 0.0% | +100.0 pts |
| Arithmetic consistency rate | 100.0% | n/a | n/a |

## Results — Mixed

12 documents.

**OCR**

| Metric | Value |
|---|---|
| Character error rate (CER) | 48.9% (3798 errors / 7769 chars, 12/12 docs) |
| Word error rate (WER) | 61.5% (755 errors / 1228 chars, 12/12 docs) |
| Digit error rate | 37.5% (588 errors / 1569 chars, 12/12 docs) |

**Fields**

| Metric | Value |
|---|---|
| Field-level exact match (micro, pooled over all field instances) | 22.6% |
| Normalized field exact match (micro) | 29.8% |
| Field-level exact match (macro, mean over fields) | 22.6% |
| Normalized field exact match (macro) | 29.8% |
| Precision | 65.8% |
| Recall | 35.2% |
| F1 | 45.9% |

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

**Arithmetic:** `subtotal + vat == total` held on 1/1 evaluable documents (100.0%); 11 document(s) had a missing amount and could not be evaluated.

**Oracle vs. real**

| Metric | Oracle OCR (perfect recognition) | Real OCR (system under test) | Gap |
|---|---|---|---|
| Field exact match (normalized, micro) | 100.0% | 29.8% | +70.2 pts |
| Field F1 | 100.0% | 45.9% | +54.1 pts |
| Line-item cell accuracy | 100.0% | 0.0% | +100.0 pts |
| Arithmetic consistency rate | 100.0% | 100.0% | +0.0 pts |

## Results by field (overall)

| Field | Docs | Exact match | Normalized match (accuracy) | Precision | Recall | F1 |
|---|---|---|---|---|---|---|
| `currency` | 36 | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| `customer_name` | 36 | 36.1% | 36.1% | 65.0% | 44.8% | 53.1% |
| `document_type` | 36 | 0.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| `due_date` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `invoice_number` | 36 | 0.0% | 0.0% | 0.0% | 0.0% | n/a |
| `issue_date` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `payment_terms` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `purchase_order_number` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `subtotal` | 36 | 36.1% | 36.1% | 92.9% | 37.1% | 53.1% |
| `total_amount` | 36 | 33.3% | 33.3% | 100.0% | 33.3% | 50.0% |
| `vat_amount` | 36 | 97.2% | 97.2% | 97.2% | 100.0% | 98.6% |
| `vendor_address` | 36 | 47.2% | 47.2% | 56.7% | 73.9% | 64.2% |
| `vendor_name` | 36 | 66.7% | 66.7% | 70.6% | 92.3% | 80.0% |
| `vendor_tax_registration_number` | 36 | 33.3% | 33.3% | 33.3% | 100.0% | 50.0% |

## Representative failures

| Field | Document | Language | Expected | Predicted | Confidence | Flagged |
|---|---|---|---|---|---|---|
| `customer_name` | eval-ar-000 | ar | `مؤسسة رياح الشمال` | `None` | 0.00 | yes |
| `customer_name` | eval-ar-001 | ar | `القابضة الكثبان الفضية` | `None` | 0.00 | yes |
| `customer_name` | eval-ar-002 | ar | `مجموعة الميناء الأزرق` | `None` | 0.00 | yes |
| `due_date` | eval-ar-000 | ar | `2026-04-13` | `None` | 0.00 | yes |
| `due_date` | eval-ar-001 | ar | `2026-12-15` | `None` | 0.00 | yes |
| `due_date` | eval-ar-002 | ar | `2027-01-22` | `None` | 0.00 | yes |
| `invoice_number` | eval-en-000 | en | `INV-2026-612317` | `No.:INV-2026-612317` | 0.82 | no |
| `invoice_number` | eval-en-001 | en | `INV-2026-116763` | `No.:INV-2026-116763` | 0.82 | no |
| `invoice_number` | eval-en-002 | en | `INV-2026-879791` | `No.:INV-2026-879791` | 0.82 | no |
| `issue_date` | eval-ar-000 | ar | `2026-02-27` | `None` | 0.00 | yes |
| `issue_date` | eval-ar-001 | ar | `2026-10-16` | `None` | 0.00 | yes |
| `issue_date` | eval-ar-002 | ar | `2026-12-23` | `None` | 0.00 | yes |
| `line_items.description` | eval-en-000 | en | `Steel fittings` | `Steel fittin` | 0.96 | no |
| `line_items.description` | eval-en-002 | en | `Safety equipment` | `None` | 0.00 | no |
| `line_items.description` | eval-en-002 | en | `Office furniture` | `None` | 0.00 | no |
| `line_items.quantity` | eval-en-002 | en | `21` | `None` | 0.00 | no |
| `line_items.quantity` | eval-en-002 | en | `24` | `None` | 0.00 | no |
| `line_items.quantity` | eval-en-002 | en | `1` | `None` | 0.00 | no |
| `line_items.tax` | eval-en-002 | en | `12214.13` | `None` | 0.00 | no |
| `line_items.tax` | eval-en-002 | en | `10344.60` | `None` | 0.00 | no |
| `line_items.tax` | eval-en-002 | en | `267.60` | `None` | 0.00 | no |
| `line_items.total` | eval-en-002 | en | `81427.50` | `None` | 0.00 | no |
| `line_items.total` | eval-en-002 | en | `68964.00` | `None` | 0.00 | no |
| `line_items.total` | eval-en-002 | en | `1784.00` | `None` | 0.00 | no |
| `line_items.unit_price` | eval-en-002 | en | `3877.50` | `None` | 0.00 | no |
| `line_items.unit_price` | eval-en-002 | en | `2873.50` | `None` | 0.00 | no |
| `line_items.unit_price` | eval-en-002 | en | `1784.00` | `None` | 0.00 | no |
| `payment_terms` | eval-ar-000 | ar | `صافي 45 يوم` | `None` | 0.00 | yes |
| `payment_terms` | eval-ar-001 | ar | `صافي 30 يوم` | `None` | 0.00 | yes |
| `payment_terms` | eval-ar-002 | ar | `صافي 60 يوم` | `None` | 0.00 | yes |
| `purchase_order_number` | eval-ar-000 | ar | `PO-2026-9128` | `None` | 0.00 | yes |
| `purchase_order_number` | eval-ar-001 | ar | `PO-2026-0154` | `None` | 0.00 | yes |
| `purchase_order_number` | eval-ar-002 | ar | `PO-2026-9095` | `None` | 0.00 | yes |
| `subtotal` | eval-ar-000 | ar | `166009.50` | `None` | 0.00 | yes |
| `subtotal` | eval-ar-001 | ar | `163561.00` | `None` | 0.00 | yes |
| `subtotal` | eval-ar-002 | ar | `74306.00` | `None` | 0.00 | yes |
| `total_amount` | eval-en-002 | en | `175001.83` | `None` | 0.00 | yes |
| `total_amount` | eval-en-008 | en | `24426.68` | `None` | 0.00 | yes |
| `total_amount` | eval-ar-000 | ar | `190910.93` | `None` | 0.00 | yes |
| `vat_amount` | eval-mixed-000 | mixed | `8217.18` | `None` | 0.46 | yes |
| `vendor_address` | eval-en-004 | en | `125 Sheikh Zayed Road, Jeddah` | `12 Sheikh Zayed Road, Jeddah` | 0.48 | yes |
| `vendor_address` | eval-ar-001 | ar | `شارع العليا، الرياض` | `شارع العيا الياض` | 0.68 | yes |
| `vendor_address` | eval-ar-002 | ar | `شارع الوصل، الشارقة` | `مجموعة الميناء الأرق` | 0.77 | no |
| `vendor_name` | eval-ar-002 | ar | `قمة الصحراء للحلول` | `الرقمالضري` | 0.70 | yes |
| `vendor_name` | eval-ar-003 | ar | `أفق الخليج للتوريدات` | `الرقمالضري` | 0.71 | yes |
| `vendor_name` | eval-ar-004 | ar | `النور للتجارة ذ.م.م` | `شارع الكورنيش، أبوظبي` | 0.83 | no |
| `vendor_tax_registration_number` | eval-ar-000 | ar | `336916494971273` | `24,901.43` | 0.91 | no |
| `vendor_tax_registration_number` | eval-ar-001 | ar | `331870885450073` | `24,534.15` | 0.91 | no |
| `vendor_tax_registration_number` | eval-ar-002 | ar | `326141838617593` | `11,145.90` | 0.91 | no |

Showing 49 of 699 recorded mismatches (up to 3 per field). The complete list, including every line-item cell mismatch, is in `failures.json`.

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
python -m evaluation.run --provider rapidocr --device cpu
```
