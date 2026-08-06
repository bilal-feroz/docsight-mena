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
- [ ] P0b — promote `effective_value`/`has_evidence` to computed fields + test
- [ ] P0c — scaffold `frontend/` (Next.js + TS), API client, types matching backend schemas
- [ ] P0d — upload flow (dropzone, validation errors, queued/processing poll)
- [ ] P0e — viewer (page image + SVG bbox overlay, scales on resize)
- [ ] P0f — review panel (fields list, predicted/effective/confidence, correction editor)
- [ ] P0g — correction save/cancel, refetch effective result, export view/download
- [ ] P0h — responsive layout (desktop split, stacked mobile, no horizontal scroll)
- [ ] P1 — frontend tests (Vitest + Testing Library) per the listed scenarios
- [ ] P2 — root dev script + Docker Compose (api, worker, frontend; sqlite file, no extra infra)
- [ ] P3 — GitHub Actions CI (backend + frontend jobs)
- [ ] P4 — README rewrite + demo flow doc
- [ ] Final verification pass + code-review skill on branch diff

## Commands run (append as executed)

- `uv run pytest -q -m "not slow"` → 818 passed, 2 skipped (baseline, pre-change)

## Blockers

None yet.
