# ADR-0005 — LiLT + XLM-RoBERTa as the single future learned model

**Status:** proposed · **Date:** 2026-08-04

## Context

The brief asks for *one* defensible learned layout-aware model, designed into
the architecture now and trained later — not a menu of four. Selection criteria:
task fit, annotation requirements, **Arabic handling**, compute on a 4 GB-VRAM
RTX 3050, local reproducibility, **model licence**, and expected gain over the
rule-based baseline.

## Decision

**LiLT (`SCUT-DLVCLab/lilt-roberta-en-base` architecture) combined with an
XLM-RoBERTa text encoder**, for token classification (BIO tagging over OCR
tokens).

## Comparison

| Model | Licence | Arabic | 4 GB VRAM | Verdict |
|---|---|---|---|---|
| **LiLT + XLM-R** | **MIT** | via XLM-R (100 languages, incl. Arabic) | ~0.1 B, fine-tunable at small batch + AMP | **selected** |
| LayoutLMv3 | **CC BY-NC-SA 4.0** | English-centric tokenizer | 0.1 B, would fit | rejected |
| LayoutXLM | CC BY-NC-SA 4.0 | multilingual (InfoXLM) | would fit | rejected |
| Donut | MIT | OCR-free, needs large data | too large to train here | rejected |
| Table Transformer | MIT | n/a — table structure only | fits | complementary, not a substitute |

**LayoutLMv3 and LayoutXLM are rejected on licence.** Verified directly from the
model card: *"The content of this project itself is licensed under the
Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)"*.
Non-commercial and share-alike are both incompatible with an MIT project, and
NC would quietly poison the repo. LayoutLMv3 is the field's default choice and
choosing it without reading the licence is the common mistake here.

**Donut is rejected on compute and data.** OCR-free encoder-decoder models need
large training volume to learn reading *and* extraction jointly. On 4 GB VRAM
with a synthetic corpus of ~100 documents this cannot produce anything
meaningful, and pretending otherwise would be exactly the dishonesty the brief
forbids.

**LiLT is selected** because it decouples layout from language by design: a
lightweight layout transformer is pretrained once and then paired with *any*
RoBERTa-family text encoder. Pairing it with XLM-RoBERTa gives Arabic without
retraining the layout side — which is precisely this project's problem. It is
MIT-licensed and ~0.1 B parameters, so LoRA or full fine-tuning at batch size 1–2
with gradient accumulation and mixed precision fits in 4 GB.

**Table Transformer** stays noted as complementary: it solves table *structure*,
which is a different problem from field tagging, and could later improve
line-item extraction specifically.

## Integration design (built now, trained later)

- Converter consumes the models the baseline already produces — `OcrPage` tokens
  plus `InvoiceDocument` ground truth — and emits token/bbox/BIO records. No
  new annotation format.
- The learned extractor implements the same `FieldExtractor` protocol as the
  rule-based one, selected by config, so both can run and be compared.

## Honesty constraint

Nothing in `training/` will be described as trained. If a smoke run executes, it
will be labelled a **smoke test that validates the pipeline, not a trained
model**, and its numbers will not enter the README metrics table.

## Consequences

- Whole stack stays MIT-compatible.
- Risk: LiLT's Hugging Face integration is less travelled than LayoutLMv3's, so
  expect more friction in the converter. Accepted — a licence problem is not
  fixable later, a friction problem is.
