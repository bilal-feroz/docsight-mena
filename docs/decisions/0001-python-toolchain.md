# ADR-0001 — Python 3.12 via uv

**Status:** proposed · **Date:** 2026-08-04

## Context

The host has Python 3.11.9 on PATH, 3.13 as the `py` default, and a uv-managed
CPython **3.12.13**. The brief specifies Python 3.12. Docker images and CI must
match the local interpreter or "works on my machine" becomes the debugging mode.

## Decision

Pin **Python 3.12** and manage it with **uv**, which is already installed.
`.python-version` pins `3.12`; uv provisions the interpreter, so contributors do
not need a matching system Python. Lock with `uv.lock`, committed.

## Why not the alternatives

- **System 3.11** — below the specified version, and `numpy>=2.5` now requires
  `>=3.12`.
- **3.13** — torch, easyocr and the scientific stack have thinner wheel coverage;
  a missing wheel means a source build on Windows, which is a dead end here.
- **Poetry / pip-tools** — neither is installed, both are slower, and neither
  provisions interpreters. Adding one would be a tool for the sake of a tool.

## Consequences

- One command bootstraps a contributor: `uv sync`.
- CI and Docker pin the same `3.12`.
- uv's resolver is strict; a genuinely unresolvable pin fails fast rather than
  silently installing something incompatible.
- Risk: uv is younger than pip. Mitigated because `uv.lock` is committed and
  `uv pip install -r` remains a fallback path.
