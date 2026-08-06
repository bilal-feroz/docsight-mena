#!/usr/bin/env bash
# Start the API, worker and frontend together for local development.
#
# Run from the repo root: bash scripts/dev.sh
#
# Uses the `oracle` OCR provider by default (deterministic, no model
# download) unless DOCSIGHT_OCR_PROVIDER is already set in the environment
# or in backend/.env. All three processes are stopped together on Ctrl+C.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ ! -d backend/.venv ]; then
  echo "backend/.venv not found — run: (cd backend && uv sync)" >&2
  exit 1
fi
if [ ! -d frontend/node_modules ]; then
  echo "frontend/node_modules not found — run: (cd frontend && npm install)" >&2
  exit 1
fi

pids=()
cleanup() {
  echo
  echo "Stopping..."
  for pid in "${pids[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

echo "Starting API on http://localhost:8000 ..."
(cd backend && uv run uvicorn docsight.api.app:create_app --factory --host 127.0.0.1 --port 8000) &
pids+=("$!")

echo "Starting worker ..."
(cd backend && uv run python -m docsight.worker) &
pids+=("$!")

echo "Starting frontend on http://localhost:3000 ..."
(cd frontend && npm run dev) &
pids+=("$!")

echo
echo "API:      http://localhost:8000/api/v1"
echo "Frontend: http://localhost:3000"
echo "Press Ctrl+C to stop everything."
wait
