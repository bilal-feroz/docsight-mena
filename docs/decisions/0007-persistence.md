# ADR-0007 — SQLite now, Postgres-portable by construction

**Status:** proposed · **Date:** 2026-08-04

## Decision

SQLite via **SQLAlchemy 2.0** typed ORM, with **Alembic** migrations from the
first commit. Postgres must be a connection-string change, not a rewrite.

## Portability rules

- No SQLite-specific SQL; no reliance on `AUTOINCREMENT` or `rowid`.
- **ULID** primary keys generated in Python, stored `VARCHAR(26)`. Sortable by
  creation time, no sequence, no cross-database identity semantics.
- JSON payloads use SQLAlchemy's `JSON` type, not `TEXT` plus manual
  `json.dumps`, so Postgres upgrades to `JSONB` by changing the column type.
- Timestamps are timezone-aware UTC. SQLite has no native timestamp type, so
  this must be enforced in the model layer or it silently breaks on migration.
- Alembic from commit one — retrofitting migrations onto an existing schema is
  strictly worse than starting with them.

## Schema

| Table | Purpose |
|---|---|
| `documents` | id, status, original_filename, media_type, size_bytes, page_count, timings JSON, error, created_at, updated_at |
| `extractions` | document_id, payload JSON, ocr_provider, pipeline_version, created_at |
| `corrections` | document_id, field_path, old_value, new_value, created_at — **append-only** |

## Why corrections are append-only

An in-place update loses the original prediction. Keeping the full history means
the evaluation harness can later answer *"what did humans actually have to
fix?"* — which is the most honest quality signal a document-AI system can
produce, and it requires no labelled test set at all. Overwriting would discard
that for no benefit.

`field_path` is a dotted path (`line_items.0.unit_price`) so nested corrections
need no separate table.

## Consequences

- The worker polls `documents` for `status='pending'`; job state and document
  state stay in one place at v0.1 scale.
- SQLite's single-writer model is fine for one worker. It is **the** thing that
  breaks first under concurrency — which is exactly when Postgres arrives.
- Cost: SQLAlchemy plus Alembic is heavier than raw `sqlite3`. Justified by the
  migration path and by typed models catching schema drift at type-check time.
