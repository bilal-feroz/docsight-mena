# ADR-0002 — pypdfium2 for PDF rendering, not PyMuPDF

**Status:** proposed · **Date:** 2026-08-04

## Context

PDF pages must be rasterized before OCR. PyMuPDF is the usual default and is
excellent software. Two problems make it wrong here.

## Decision

Use **pypdfium2 5.12.1** (PDFium 152.0.7947.0), render-only.

## Why

**Licence.** PyMuPDF is dual-licensed **AGPL-3.0 or commercial** — confirmed
from its PyPI metadata: `"Dual Licensed - GNU AFFERO GPL 3.0 or ..."`. AGPL is
viral over network use. Shipping it inside an MIT-licensed portfolio project
that runs as a web service is a licence conflict, not a technicality.
pypdfium2 is **BSD-3-Clause / Apache-2.0**.

**Security.** PDFium is Chrome's PDF engine, continuously fuzzed via OSS-Fuzz. It
is the most-exercised PDF parser available. The brief asks to keep the parser
surface narrow; pypdfium2's render-only use does exactly that.

**Performance is not a factor.** Measured on this host: pypdfium2 renders an A4
page at 200 DPI in **0.06 s**, against ~28 s of OCR. Rendering is 0.2% of the
pipeline. Choosing a library here on speed would be optimizing noise.

## Consequences

- We forgo PyMuPDF's rich text-layer extraction. Acceptable: v0.1 deliberately
  routes everything through OCR so scanned and digital PDFs share one code path
  (see `security.md`).
- If a text layer is wanted later, `pypdfium2` exposes text extraction, or
  `pdfplumber`/`pypdf` (both permissive) can be added without touching the
  render path.
- pypdfium2 v5 changed its version API (`pdfium.version.*`, not `V_PYPDFIUM2`);
  discovered during probing and worth noting when reading older examples.
