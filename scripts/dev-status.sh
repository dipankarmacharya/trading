#!/usr/bin/env bash
# Report TraderOS local API / web listener status.
set -euo pipefail

API_PORT="${TRADEROS_PORT:-8000}"
WEB_PORT="${TRADEROS_WEB_PORT:-3000}"
API_HOST="${TRADEROS_HOST:-127.0.0.1}"

show() {
  local name="$1"
  local port="$2"
  local url="$3"
  local pids
  pids="$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
  if [[ -z "$pids" ]]; then
    echo "$name :${port} DOWN"
    return
  fi
  echo "$name :${port} UP  pid(s)=$(echo "$pids" | tr '\n' ' ')  $url"
}

show "API" "$API_PORT" "http://${API_HOST}:${API_PORT}/docs"
show "Web" "$WEB_PORT" "http://127.0.0.1:${WEB_PORT}"

if curl -fsS --max-time 2 "http://${API_HOST}:${API_PORT}/api/health" >/dev/null 2>&1; then
  echo "API health: OK"
else
  echo "API health: unreachable (start with ./scripts/dev-start.sh)"
fi
