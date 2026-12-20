#!/usr/bin/env bash
# Start the stack described by docker-compose.yml without Docker.
#
# This exists because the compose file is the contract and CI builds its images,
# but a machine without a Docker daemon still has to be able to prove the
# application starts and serves requests. It starts the same services, in the
# same order, and reports honestly which ones it could not start.
#
#   scripts/start_stack_native.sh start   # start everything available
#   scripts/start_stack_native.sh status  # probe each service
#   scripts/start_stack_native.sh stop    # stop what this script started
#
# What it cannot do: run the containers themselves. Postgres here is the
# embedded server from `pgserver` (no pgvector extension), Redis and Neo4j are
# not installed, and the Celery worker has no tasks until later milestones.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STATE="$ROOT/.stack"
LOGS="$STATE/logs"
PIDS="$STATE/pids"
PYTHON="$ROOT/backend/.venv/bin/python"
QDRANT_BINARY="${AEGIS_QDRANT_BINARY:-/tmp/qdrant}"
PG_DATA="${AEGIS_NATIVE_PG_DATA:-/tmp/aegis-stack-pg}"
API_PORT="${AEGIS_NATIVE_API_PORT:-8000}"
WEB_PORT="${AEGIS_NATIVE_WEB_PORT:-4173}"

mkdir -p "$LOGS" "$PIDS"

log() { printf '%s\n' "$*"; }

wait_for() { # wait_for <name> <url> <seconds>
  local name="$1" url="$2" seconds="${3:-40}" started
  started=$(date +%s)
  while [ $(( $(date +%s) - started )) -lt "$seconds" ]; do
    if curl -fsS -o /dev/null "$url" 2>/dev/null; then return 0; fi
    sleep 1
  done
  log "  ! $name did not answer at $url within ${seconds}s"
  return 1
}

start_postgres() {
  if [ -f "$PIDS/postgres.pid" ] && kill -0 "$(cat "$PIDS/postgres.pid")" 2>/dev/null; then
    log "  = postgres already running"; return 0
  fi
  mkdir -p "$PG_DATA"
  "$PYTHON" - "$PG_DATA" > "$LOGS/postgres.log" 2>&1 <<'PY' &
import pathlib, sys, time
import pgserver
server = pgserver.get_server(pathlib.Path(sys.argv[1]))
print(server.get_uri(), flush=True)
while True:
    time.sleep(3600)
PY
  echo $! > "$PIDS/postgres.pid"
  local started
  started=$(date +%s)
  while [ $(( $(date +%s) - started )) -lt 40 ]; do
    if "$PYTHON" -c "
import psycopg, sys
try:
    psycopg.connect('postgresql://postgres@/postgres?host=$PG_DATA', connect_timeout=2).close()
except Exception:
    sys.exit(1)
" 2>/dev/null; then
      "$PYTHON" -c "
import psycopg
with psycopg.connect('postgresql://postgres@/postgres?host=$PG_DATA', autocommit=True) as connection:
    exists = connection.execute(\"SELECT 1 FROM pg_database WHERE datname = 'aegis'\").fetchone()
    if not exists:
        connection.execute('CREATE DATABASE aegis')
" >> "$LOGS/postgres.log" 2>&1
      log "  + postgres  (embedded, socket $PG_DATA, database aegis)"
      return 0
    fi
    sleep 1
  done
  log "  ! postgres failed to start; see $LOGS/postgres.log"
  return 1
}

start_qdrant() {
  if curl -fsS -o /dev/null "http://127.0.0.1:6333/healthz" 2>/dev/null; then
    log "  = qdrant already running"; return 0
  fi
  if [ ! -x "$QDRANT_BINARY" ] && [ ! -f "$QDRANT_BINARY" ]; then
    log "  - qdrant    not started: no binary at $QDRANT_BINARY (set AEGIS_QDRANT_BINARY)"
    return 1
  fi
  mkdir -p "$STATE/qdrant"
  ( cd "$STATE/qdrant" && QDRANT__SERVICE__HTTP_PORT=6333 QDRANT__SERVICE__GRPC_PORT=6334 \
      QDRANT__TELEMETRY_DISABLED=true "$QDRANT_BINARY" > "$LOGS/qdrant.log" 2>&1 & echo $! > "$PIDS/qdrant.pid" )
  if wait_for qdrant "http://127.0.0.1:6333/healthz" 40; then
    log "  + qdrant    http://127.0.0.1:6333"
    return 0
  fi
  return 1
}

start_api() {
  if curl -fsS -o /dev/null "http://127.0.0.1:$API_PORT/api/v1/health/live" 2>/dev/null; then
    log "  = api already running"; return 0
  fi
  export AEGIS_DB_URL="postgresql+psycopg://postgres@/aegis?host=$PG_DATA"
  export AEGIS_ENVIRONMENT="development"
  export AEGIS_DEPLOYMENT_MODE="${AEGIS_DEPLOYMENT_MODE:-demo}"
  export AEGIS_SECURITY_JWT_SECRET="${AEGIS_SECURITY_JWT_SECRET:-native-stack-secret-not-for-production}"
  export AEGIS_STORAGE_ROOT="${AEGIS_STORAGE_ROOT:-$STATE/storage}"
  ( cd "$ROOT/backend" && "$ROOT/backend/.venv/bin/alembic" upgrade head >> "$LOGS/api.log" 2>&1 )
  if [ $? -ne 0 ]; then
    log "  ! migrations failed; see $LOGS/api.log"
    return 1
  fi
  ( cd "$ROOT/backend" && exec "$ROOT/backend/.venv/bin/uvicorn" app.main:app \
      --host 127.0.0.1 --port "$API_PORT" >> "$LOGS/api.log" 2>&1 ) &
  echo $! > "$PIDS/api.pid"
  if wait_for api "http://127.0.0.1:$API_PORT/api/v1/health/live" 60; then
    log "  + api       http://127.0.0.1:$API_PORT/api/v1/health/ready"
    return 0
  fi
  return 1
}

start_frontend() {
  if curl -fsS -o /dev/null "http://127.0.0.1:$WEB_PORT/" 2>/dev/null; then
    log "  = frontend already running"; return 0
  fi
  if [ ! -d "$ROOT/frontend/node_modules" ]; then
    log "  - frontend  not started: run npm install in frontend/"
    return 1
  fi
  ( cd "$ROOT/frontend" && npm run build > "$LOGS/frontend.log" 2>&1 )
  ( cd "$ROOT/frontend" && exec npx vite preview --host 127.0.0.1 --port "$WEB_PORT" \
      --strictPort >> "$LOGS/frontend.log" 2>&1 ) &
  echo $! > "$PIDS/frontend.pid"
  if wait_for frontend "http://127.0.0.1:$WEB_PORT/" 60; then
    log "  + frontend  http://127.0.0.1:$WEB_PORT"
    return 0
  fi
  return 1
}

report_unavailable() {
  log "  - redis     not started: no Redis server on this machine (rate limiting uses the"
  log "              in-process limiter, Celery has no tasks yet)"
  log "  - neo4j     not started: no Neo4j server on this machine (graph arrives in Milestone 7)"
  log "  - worker    not started: no Celery tasks exist yet"
}

probe() {
  local label="$1" url="$2" code
  code=$(curl -s -o /dev/null -w '%{http_code}' "$url" 2>/dev/null)
  printf '  %-10s %-52s %s\n' "$label" "$url" "${code:-unreachable}"
}

case "${1:-start}" in
  start)
    log "Starting the AEGIS stack natively (Docker not required)"
    log "Services:"
    start_postgres
    start_qdrant
    start_api
    start_frontend
    report_unavailable
    log ""
    log "Health:"
    probe api "http://127.0.0.1:$API_PORT/api/v1/health/live"
    probe api-ready "http://127.0.0.1:$API_PORT/api/v1/health/ready"
    probe frontend "http://127.0.0.1:$WEB_PORT/"
    probe qdrant "http://127.0.0.1:6333/healthz"
    log ""
    log "Logs in $LOGS, pids in $PIDS. Stop with: $0 stop"
    ;;
  status)
    probe api "http://127.0.0.1:$API_PORT/api/v1/health/live"
    probe api-ready "http://127.0.0.1:$API_PORT/api/v1/health/ready"
    probe frontend "http://127.0.0.1:$WEB_PORT/"
    probe qdrant "http://127.0.0.1:6333/healthz"
    ;;
  stop)
    for name in frontend api qdrant postgres; do
      if [ -f "$PIDS/$name.pid" ]; then
        pid="$(cat "$PIDS/$name.pid")"
        kill "$pid" 2>/dev/null && log "  stopped $name ($pid)"
        rm -f "$PIDS/$name.pid"
      fi
    done
    ;;
  *)
    log "usage: $0 {start|status|stop}"
    exit 2
    ;;
esac
