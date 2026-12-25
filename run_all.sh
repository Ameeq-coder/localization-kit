#!/bin/bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"

find_lan_ip() {
  local iface ip

  if command -v route >/dev/null 2>&1; then
    iface="$(route get default 2>/dev/null | awk '/interface:/{print $2}' | head -n 1)"
    if [[ -n "${iface:-}" ]] && command -v ipconfig >/dev/null 2>&1; then
      ip="$(ipconfig getifaddr "$iface" 2>/dev/null || true)"
      if [[ -n "${ip:-}" ]]; then
        printf '%s\n' "$ip"
        return 0
      fi
    fi
  fi

  for iface in en0 en1 bridge100; do
    if command -v ipconfig >/dev/null 2>&1; then
      ip="$(ipconfig getifaddr "$iface" 2>/dev/null || true)"
      if [[ -n "${ip:-}" ]]; then
        printf '%s\n' "$ip"
        return 0
      fi
    fi
  done

  if command -v hostname >/dev/null 2>&1; then
    ip="$(hostname -I 2>/dev/null | awk '{print $1}' || true)"
    if [[ -n "${ip:-}" ]]; then
      printf '%s\n' "$ip"
      return 0
    fi
  fi

  printf '%s\n' "127.0.0.1"
}

activate_python_env() {
  local env_dir
  for env_dir in "$ROOT_DIR/venv" "$ROOT_DIR/.venv" "$ROOT_DIR/.venv313"; do
    if [[ -f "$env_dir/bin/activate" ]]; then
      # shellcheck disable=SC1090
      source "$env_dir/bin/activate"
      return 0
    fi
  done

  return 0
}

port_in_use() {
  local port=$1

  if command -v lsof >/dev/null 2>&1; then
    lsof -ti tcp:"$port" >/dev/null 2>&1
    return $?
  fi

  return 1
}

cleanup() {
  local exit_code=$?

  if [[ -n "${FRONTEND_PID:-}" ]]; then
    kill "$FRONTEND_PID" 2>/dev/null || true
  fi

  if [[ -n "${BACKEND_PID:-}" ]]; then
    kill "$BACKEND_PID" 2>/dev/null || true
  fi

  wait 2>/dev/null || true
  exit "$exit_code"
}

LAN_IP="$(find_lan_ip)"
API_URL="http://${LAN_IP}:${BACKEND_PORT}/api"

trap cleanup EXIT INT TERM

if port_in_use "$BACKEND_PORT"; then
  echo "Backend port ${BACKEND_PORT} is already in use."
  echo "Run with a different port, for example: BACKEND_PORT=8001 ./run_all.sh"
  exit 1
fi

if port_in_use "$FRONTEND_PORT"; then
  echo "Frontend port ${FRONTEND_PORT} is already in use."
  echo "Run with a different port, for example: FRONTEND_PORT=3001 ./run_all.sh"
  exit 1
fi

cd "$ROOT_DIR"
activate_python_env

echo "Starting backend on http://0.0.0.0:${BACKEND_PORT}"
uvicorn backend.main:app --reload --host 0.0.0.0 --port "$BACKEND_PORT" &
BACKEND_PID=$!

echo "Starting frontend on http://0.0.0.0:${FRONTEND_PORT}"
echo "Frontend on this machine: http://localhost:${FRONTEND_PORT}"
echo "Frontend on LAN: http://${LAN_IP}:${FRONTEND_PORT}"
echo "Frontend will call backend at: ${API_URL}"

cd "$ROOT_DIR/frontend"
NEXT_PUBLIC_API_URL="$API_URL" npm run dev -- --hostname 0.0.0.0 --port "$FRONTEND_PORT" &
FRONTEND_PID=$!

wait "$FRONTEND_PID"
