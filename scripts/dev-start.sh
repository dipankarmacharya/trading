#!/usr/bin/env bash
# TraderOS AI — local Mac development launcher (Phase 5.4)
# Starts API (127.0.0.1:8000) and Next.js (127.0.0.1:3000) if not already running.
# Does NOT kill unrelated processes. Does NOT bind 0.0.0.0.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
API_PORT="${TRADEROS_PORT:-8000}"
WEB_PORT="${TRADEROS_WEB_PORT:-3000}"
API_HOST="${TRADEROS_HOST:-127.0.0.1}"
LOG_DIR="${ROOT}/.traderos-dev"
mkdir -p "$LOG_DIR"

port_pids() {
  local port="$1"
  lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true
}

echo "TraderOS AI local start"
echo "  repo: $ROOT"
echo "  API:  http://${API_HOST}:${API_PORT}"
echo "  WEB:  http://127.0.0.1:${WEB_PORT}"

API_PIDS="$(port_pids "$API_PORT")"
if [[ -n "$API_PIDS" ]]; then
  echo "API already listening on :${API_PORT} (pid(s): $(echo "$API_PIDS" | tr '\n' ' '))"
  echo "  Skipping API start. Use scripts/dev-stop.sh if you need a clean restart."
else
  if [[ ! -d "$ROOT/apps/api/.venv" ]]; then
    echo "ERROR: apps/api/.venv missing — create with: cd apps/api && python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt" >&2
    exit 1
  fi
  # shellcheck disable=SC1091
  source "$ROOT/apps/api/.venv/bin/activate"
  (
    cd "$ROOT/apps/api"
    export PYTHONPATH=.
    export TRADEROS_HOST="$API_HOST"
    export TRADEROS_PORT="$API_PORT"
    nohup python -m app >"$LOG_DIR/api.log" 2>&1 &
    echo $! >"$LOG_DIR/api.pid"
  )
  echo "API started (pid $(cat "$LOG_DIR/api.pid")) → $LOG_DIR/api.log"
fi

WEB_PIDS="$(port_pids "$WEB_PORT")"
if [[ -n "$WEB_PIDS" ]]; then
  echo "Web already listening on :${WEB_PORT} (pid(s): $(echo "$WEB_PIDS" | tr '\n' ' '))"
  echo "  Skipping web start. Use scripts/dev-stop.sh if you need a clean restart."
else
  if [[ ! -d "$ROOT/apps/web/node_modules" ]]; then
    echo "ERROR: apps/web/node_modules missing — run: cd apps/web && npm install" >&2
    exit 1
  fi
  (
    cd "$ROOT/apps/web"
    # Dev uses .next-dev (see package.json) to avoid colliding with production .next
    nohup npm run dev >"$LOG_DIR/web.log" 2>&1 &
    echo $! >"$LOG_DIR/web.pid"
  )
  echo "Web started (pid $(cat "$LOG_DIR/web.pid")) → $LOG_DIR/web.log"
fi

echo
echo "Open http://127.0.0.1:${WEB_PORT}"
echo "API docs http://${API_HOST}:${API_PORT}/docs"
echo "Status:  ./scripts/dev-status.sh"
echo "Stop:    ./scripts/dev-stop.sh"
echo
echo "Security: API binds localhost only. Not for public internet exposure."
