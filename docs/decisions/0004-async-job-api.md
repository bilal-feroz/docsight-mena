# ADR-0004 — Asynchronous job API with a separate worker process

**Status:** proposed · **Date:** 2026-08-04

## Context

The natural first design is `POST /extract` returning the result. Measurement
killed it.

EasyOCR `['ar','en']` on CPU, synthetic A4 invoice, median of 3 runs:

| DPI | Pixels | Latency | Key numeric fields correct |
|---|---|---|---|
| 200 | 1654×2339 | 33.16 s | 3/4 |
| **150** | **1240×1754** | **27.60 s** | **4/4** |
| 110 | 910×1287 | 22.24 s | 3/4 |

~28 s for a single page. A 20-page PDF is ~9 minutes.

## Decision

1. **Asynchronous job API.** `POST /api/v1/documents` validates, persists and
   returns `202` with a `document_id`. The client polls `GET /documents/{id}`.
2. **Separate worker process** consuming a `jobs` table in SQLite, not a
   FastAPI `BackgroundTask`.
3. **Default render DPI = 150**, because it was both faster *and* more accurate
   than 200 DPI in the measurement above.

## Why a separate process, not a background task

OCR is native code holding the GIL for tens of seconds. In-process it would
stall `/health`, `/ready` and every concurrent request — a liveness probe that
times out during normal work is worse than no probe. A separate process also
lets the worker hold a warm `easyocr.Reader` (construction cost measured at
**36.3 s** including download) without that memory sitting in every API worker.

## Why polling and not a broker

Celery/RQ/Redis would add a service, a dependency and a failure mode to move
jobs between two processes on one machine. At v0.1 volume a `SELECT ... WHERE
status='pending' ORDER BY created_at LIMIT 1` with a status transition is
sufficient and observable. The brief explicitly warns against unnecessary
infrastructure.

Migration path is deliberate: the worker consumes a `JobQueue` interface. Swapping
SQLite polling for Redis/Celery later touches one class.

## Why not just make OCR faster first

GPU is available (RTX 3050, 4 GB) and would likely give a several-fold speedup,
but: it costs ~2.5 GB more disk for the CUDA torch build against 47.7 GB free,
it makes the default setup non-portable, and **even a 5× speedup leaves ~6 s per
page** — still too slow for a synchronous request under any reasonable timeout.
The architecture would not change. GPU stays an opt-in config flag.

## Consequences

- The frontend must handle `pending → processing → completed/failed` states,
  which it must do for a real product anyway.
- Per-document timeout (default 120 s) is enforceable in the worker.
- Progress can be reported per stage.
- Cost: polling latency adds up to one poll interval before a job starts.
  Irrelevant against a 28 s job.
