# v0.1 final sprint — execution checklist

Branch `feat/v0.1-finalize`, created from `main` @ `8b1a7cd` (Arabic-quality PR
#4 merged). Baseline: 818 backend tests pass, ruff/mypy assumed clean (recheck
before final commit).

Measured synthetic baseline (eval-corpus-v2, do not rerun unless OCR/normalize/
extraction changes): EN 88.1% / AR 70.8% / Mixed 66.7% normalized field
accuracy.

## Repository reconstruction findings

Backend is essentially complete and already exposes everything the review UI
needs — no extraction-behaviour changes required:

- `POST /api/v1/documents` — upload, 202 + job id
- `GET /api/v1/documents` — recent list
- `GET /api/v1/documents/{id}` — status/result poll (schema: `DocumentResponse`)
- `GET /api/v1/documents/{id}/pages/{n}/image` — corrected page PNG
- `PATCH /api/v1/documents/{id}/fields` — corrections (all-or-nothing)
- `POST /api/v1/documents/{id}/review` — review status
- `GET /api/v1/documents/{id}/export` — corrected JSON, `effective_value` per field
- `GET /api/v1/health`, `/api/v1/ready`

`ExtractedField.effective_value`/`has_evidence` are plain `@property`, not
`@computed_field`, so they're absent from `GET /documents/{id}` JSON (only
`export_payload()` adds `effective_value` manually). Smallest fix: promote both
to `@computed_field` so every response carries them — avoids the frontend
reimplementing the correction-precedence rule (P0 backend task).

**Frontend stack: Next.js App Router + TypeScript** — already decided in
`docs/architecture.md` ("Frontend" section) and `docs/backlog.md` S12, not Vite.
Documented conventions to follow: SVG overlay scaled by
`rendered_width / page_width`; review panel row per field (value, normalized,
confidence, method); hover row ↔ box is bidirectional; `dir` set per field
value not document-level, numeric fields stay `dir=ltr`; confidence shown as
value + discrete band with a non-colour cue; no animation beyond focus/hover.

Multi-page: `page_count` is recorded but extraction only reads page 1
(documented pipeline limitation, not a bug to fix here). Page image endpoint
serves any page number, so the viewer can page through images even though
fields/evidence only ever reference page 1.

No Docker, no CI, no frontend directory exist yet.

## Plan

- [x] P0a — repo reconstruction, read backend contract
- [x] P0b — promote `effective_value`/`has_evidence` to computed fields + test
- [x] P0c — scaffold `frontend/` (Next.js + TS), API client, types matching backend schemas
- [x] P0d — upload flow (dropzone, validation errors, queued/processing poll)
- [x] P0e — viewer (page image + SVG bbox overlay, scales on resize via viewBox)
- [x] P0f — review panel (fields list, predicted/effective/confidence, correction editor)
- [x] P0g — correction save/cancel, refetch effective result, export view/download
- [x] P0h — responsive layout (desktop split, stacked mobile via CSS grid breakpoint)

All of P0 live-smoke-tested against the real backend/worker — see the Commands
run log below. Manual check of the responsive/stacked breakpoint and the mixed-
language document is deferred to FINAL VERIFICATION (CSS-only change, low risk).
- [x] P1 — frontend tests (Vitest + Testing Library) per the listed scenarios — 33 tests, all green
- [x] P2 — `scripts/dev.sh` (bash, starts api+worker+frontend, oracle provider) + `docker-compose.yml` (api/worker/frontend, shared named volume for sqlite+storage, no extra infra) + `backend/Dockerfile`, `frontend/Dockerfile` (multi-stage, non-root, digest-pinned bases). `docker compose config` validates. Docker Desktop daemon was not running on this host; attempting to start it and verify an actual build in the background — will note the outcome (build success, or "config-only, unverified build" if the daemon never comes up).
- [x] P3 — `.github/workflows/ci.yml`: backend job (uv sync, ruff check/format, mypy, pytest -m "not slow"), frontend job (npm ci, lint, typecheck, test, build), both with dependency caching. Commands match what's verified locally in this doc; not run through actual GitHub Actions (no `act` installed, out of scope to add).
- [x] P4 — README rewritten: architecture overview, updated status/setup/commands, "Running the app locally" (script/manual/Docker), "Demo" (2-minute flow, references the 3 committed EN/AR/mixed samples), "Known limitations", updated repository layout. Evaluation numbers untouched (no OCR-affecting change made).
- [x] Final verification pass + review of the branch diff

## Commands run (append as executed)

- `uv run pytest -q -m "not slow"` → 818 passed, 2 skipped (baseline, pre-change)
- `uv run pytest -q -m "not slow" tests/test_api.py tests/test_schemas.py tests/test_extraction.py tests/test_generate.py` → 225 passed (after effective_value/has_evidence computed-field change)
- `uv run ruff check .`, `ruff format --check .`, `uv run mypy` → clean
- frontend: `npm install`, `npx tsc --noEmit`, `npx eslint .`, `npm run build` → all clean
- Live smoke test: real FastAPI + worker (RapidOCR provider, ad hoc local run, not the eval baseline) + `next dev`, verified via direct DOM/network inspection (Browser pane can't screenshot in this session — used javascript_tool + read_network_requests instead):
  - EN synthetic invoice: upload → poll → completed → viewer renders page image, SVG viewBox matches natural image size (1240x1754), 24 bbox rects present, click-to-select highlights matching rect, correction save round-trips (PATCH 200), effective value + "Corrected" badge update immediately, export GET returns effective_value resolved correctly.
  - AR synthetic invoice: same flow; RapidOCR is weak on Arabic (expected — ADR-0008), which usefully exercised "Not extracted" / "No page evidence" / "Needs review" / 0% confidence UI states for real. Confirmed `dir="rtl"` applied on Arabic field values.
  - Mixed-language synthetic invoice: completed, `language: mixed`, Arabic and English fields both render correctly in the same panel.
  - Responsive layout: at a 375px mobile viewport, `.review-layout`'s grid collapses to a single column and `document.body.scrollWidth === window.innerWidth` (no horizontal overflow).

- `uv run pytest -q -m "not slow"` (final) → 819 passed, 2 skipped; `uv run pytest -q` (full, incl. real EasyOCR/CUDA) → 839 passed, 2 skipped, 185s
- `uv run ruff check .`, `ruff format --check .`, `uv run mypy` (final) → clean
- frontend: `npx eslint .`, `npx tsc --noEmit`, `npx vitest run` (33 tests), `npm run build` (final) → all clean
- `docker compose config` → validates

## Code review

`/code-review` (the code-review skill) has `disable-model-invocation` set — it
can only be run by the user typing the slash command, not triggered by me.
Did a manual pass over the full `main...feat/v0.1-finalize` diff instead,
focused on: correction-precedence correctness, the computed-field change's
interaction with existing computed fields, XSS/path-safety in the new
frontend code, Dockerfile layer/cache correctness, CI action input paths,
and stale-closure/effect risks in the React hooks. No serious findings — the
one behavior worth knowing about isn't a bug: the correction `<input>`'s
`dir` is fixed from the field's predicted/effective value at open-time and
doesn't re-detect script as you type a replacement in the other script.
**Recommendation: run `/code-review` (or `/code-review ultra`) yourself for
the automated multi-agent pass this session couldn't trigger.**

## Blockers

None launch-blocking. Docker Desktop's daemon did not come up on this host
despite three separate wait attempts (~10 minutes total, including manually
launching it) — `docker compose config` validates statically (confirmed
above) but an actual `docker compose build`/`up` was never verified to
succeed on this machine. Everything else in the Definition of Finished was
verified, including through the running application in a browser.

Note: the live smoke test used RapidOCR for convenience (no torch download);
this is NOT a change to the default `oracle` dev/CI provider and does not
touch the measured EasyOCR baseline (88.1/70.8/66.7%) — no OCR eval was
rerun.
