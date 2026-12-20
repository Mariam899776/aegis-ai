#!/usr/bin/env bash
# Start the API and the frontend together for local development.
# Usage: ./scripts/dev.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ ! -x backend/.venv/bin/uvicorn ]]; then
  echo "Backend environment missing. Run: make install" >&2
  exit 1
fi

cleanup() {
  echo "Stopping..."
  kill 0 2>/dev/null || true
}
trap cleanup EXIT INT TERM

( cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000 ) &
( cd frontend && npm run dev ) &

wait
