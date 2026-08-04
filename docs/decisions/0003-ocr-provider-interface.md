# ADR-0003 — Pluggable OCR providers, with a deterministic oracle provider

**Status:** proposed · **Date:** 2026-08-04

## Context

EasyOCR is the specified baseline. Probing found real problems: version 1.7.2
was published 2024-09-24, declares an **unpinned `torch`** dependency, and is
effectively unmaintained relative to torch 2.13. It works today — verified — but
that is not a durable position. Separately, OCR costs ~28 s/page on CPU and
needs a ~100 MB model download, which makes it hostile to CI.

## Decision

Define `OcrProvider` as a `Protocol` and ship **three** implementations:

| Provider | Role | Download |
|---|---|---|
| `oracle` | replays the synthetic generator's ground-truth tokens | none |
| `easyocr` | default runtime provider (Arabic + English) | ~100 MB |
| `tesseract` | optional comparison provider | system binary, Docker |

## Why the oracle provider is the important one

It is not a mock. It is a real provider that returns real `OcrToken` objects
with real boxes, sourced from the generator's ground truth. Consequences:

- CI tests the **entire** extraction, confidence, evidence, review and export
  stack deterministically, in milliseconds, with zero downloads.
- It gives evaluation a **perfect-OCR upper bound**, which is what separates
  "our extraction rules are weak" from "OCR is weak". Without it, a low F1 is
  uninterpretable.
- It makes extraction development possible without a 28 s feedback loop.

This is the difference between a test suite that exercises the product and one
that exercises mocks.

## Why not PaddleOCR as the default

Considered seriously. Arabic support exists and accuracy on printed text is
generally reported above EasyOCR. Rejected for v0.1 because PaddleOCR **does not
handle RTL reading order** — its own issue tracker documents Arabic output
returned in left-to-right sequence — and `paddlepaddle` adds a large second deep
learning framework alongside torch on a machine with 47 GB free. EasyOCR was
verified to return Arabic in **logical order** already, which is the property
that matters most here.

RapidOCR (ONNX-exported PaddleOCR models, no Paddle dependency) is the most
credible future addition and slots in behind the same interface.

## Consequences

- The EasyOCR maintenance risk is contained to one adapter file.
- Provider is selected by config (`OCR_PROVIDER`), so evaluation can run the
  same corpus through several engines and report a comparison.
- Cost: the interface must be the lowest common denominator — word/line boxes
  plus confidence. No engine-specific features leak into the pipeline.
