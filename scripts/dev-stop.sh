#!/usr/bin/env bash
# Stop TraderOS API/web processes started for local dev.
# Only stops listeners on the configured TraderOS ports (default 8000 / 3000).
# Does not kill unrelated applications on other ports.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
API_PORT="${TRADEROS_PORT:-8000}"
WEB_PORT="${TRADEROS_WEB_PORT:-3000}"
LOG_DIR="${ROOT}/.traderos-dev"

stop_port() {
  local name="$1"
  local port="$2"
  local pids
  pids="$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
  if [[ -z "$pids" ]]; then
    echo "$name :${port} — not listening"
    return 0
  fi
  echo "$name :${port} — stopping pid(s): $(echo "$pids" | tr '\n' ' ')"
  # TERM first; escalate only if still listening
  # shellcheck disable=SC2086
  kill $pids 2>/dev/null || true
  sleep 1
  pids="$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
  if [[ -n "$pids" ]]; then
    echo "  still listening — sending KILL"
    # shellcheck disable=SC2086
    kill -9 $pids 2>/dev/null || true
  fi
}

stop_port "API" "$API_PORT"
stop_port "Web" "$WEB_PORT"

rm -f "$LOG_DIR/api.pid" "$LOG_DIR/web.pid" 2>/dev/null || true
echo "Done. (Logs kept in $LOG_DIR if present)"
