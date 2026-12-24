#!/usr/bin/env bash
set -euo pipefail

# Single control script for society-ledger-app (backend + frontend).
# Usage: ./app.sh {start|stop|restart|status}

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN_DIR="${ROOT_DIR}/.run"
BACKEND_PORT="${BACKEND_PORT:-8080}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"
HOST="${HOST:-127.0.0.1}"
DB_PATH="${DB_PATH:-${ROOT_DIR}/data/society.db}"
BACKEND_PID="${RUN_DIR}/backend.pid"
FRONTEND_PID="${RUN_DIR}/frontend.pid"

mkdir -p "${RUN_DIR}" "${ROOT_DIR}/data"

is_running() {
  local pid_file="$1"
  [ -f "${pid_file}" ] && kill -0 "$(cat "${pid_file}")" 2>/dev/null
}

find_port_pids() {
  local port="$1"
  python3 - "$port" <<'PY'
import shutil, subprocess, sys
port = int(sys.argv[1])
pids = set()
try:
    import psutil
    for conn in psutil.net_connections(kind="tcp"):
        if conn.laddr and conn.laddr.port == port and conn.pid:
            pids.add(conn.pid)
except Exception:
    pass
if not pids and shutil.which("lsof"):
    res = subprocess.run(["lsof", "-ti", f"tcp:{port}"], capture_output=True, text=True)
    for line in res.stdout.splitlines():
        if line.strip().isdigit():
            pids.add(int(line.strip()))
elif not pids and shutil.which("fuser"):
    res = subprocess.run(["fuser", f"{port}/tcp"], capture_output=True, text=True)
    for token in res.stdout.split():
        if token.isdigit():
            pids.add(int(token))
for pid in sorted(pids):
    print(pid)
PY
}

kill_pid_wait() {
  local pid="$1"
  local label="$2"
  if kill -0 "${pid}" 2>/dev/null; then
    kill "${pid}" 2>/dev/null || true
    for _ in $(seq 1 20); do
      kill -0 "${pid}" 2>/dev/null || break
      sleep 0.1
    done
    kill -0 "${pid}" 2>/dev/null && kill -9 "${pid}" 2>/dev/null || true
    echo "Stopped ${label} (PID ${pid})"
  fi
}

free_port() {
  local port="$1"
  local label="$2"
  local pids
  pids="$(find_port_pids "${port}" || true)"
  if [ -n "${pids}" ]; then
    for pid in ${pids}; do
      kill_pid_wait "${pid}" "${label} on port ${port}"
    done
    # Brief wait so OS releases the socket cleanly before re-binding
    for _ in $(seq 1 20); do
      if [ -z "$(find_port_pids "${port}" || true)" ]; then
        break
      fi
      sleep 0.1
    done
  fi
}

start_all() {
  if is_running "${BACKEND_PID}"; then
    echo "Backend already running (PID $(cat "${BACKEND_PID}"))"
  else
    (
      cd "${ROOT_DIR}/backend"
      PYTHONPATH="${ROOT_DIR}/backend/src" nohup python3 -m society_ledger \
        --db "${DB_PATH}" \
        --host "${HOST}" \
        --port "${BACKEND_PORT}" \
        --no-sample-data \
        > "${RUN_DIR}/backend.log" 2>&1 &
      echo $! > "${BACKEND_PID}"
    )
    echo "Started backend API (PID $(cat "${BACKEND_PID}")) -> http://${HOST}:${BACKEND_PORT}"
  fi

  if is_running "${FRONTEND_PID}"; then
    echo "Frontend already running (PID $(cat "${FRONTEND_PID}"))"
  else
    (
      cd "${ROOT_DIR}/frontend"
      nohup python3 - "${HOST}" "${FRONTEND_PORT}" <<'PY' > "${RUN_DIR}/frontend.log" 2>&1 &
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

class NoCacheHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()

host = sys.argv[1]
port = int(sys.argv[2])
ThreadingHTTPServer((host, port), NoCacheHandler).serve_forever()
PY
      echo $! > "${FRONTEND_PID}"
    )
    echo "Started frontend UI (PID $(cat "${FRONTEND_PID}")) -> http://${HOST}:${FRONTEND_PORT}"
  fi

  echo ""
  echo "Open:  http://127.0.0.1:${FRONTEND_PORT}"
  echo "API:   http://127.0.0.1:${BACKEND_PORT}/api/health"
  echo "Logs:  ${RUN_DIR}/backend.log  |  ${RUN_DIR}/frontend.log"
}

stop_one() {
  local name="$1"
  local pid_file="$2"
  local port="$3"
  if [ -f "${pid_file}" ]; then
    local pid
    pid="$(cat "${pid_file}")"
    if kill -0 "${pid}" 2>/dev/null; then
      kill_pid_wait "${pid}" "${name}"
    else
      echo "${name}: stale PID file cleaned (${pid})"
    fi
    rm -f "${pid_file}"
  fi
  free_port "${port}" "${name}"
}

stop_all() {
  stop_one "frontend" "${FRONTEND_PID}" "${FRONTEND_PORT}"
  stop_one "backend" "${BACKEND_PID}" "${BACKEND_PORT}"
}

status_all() {
  if is_running "${BACKEND_PID}"; then
    echo "backend:  RUNNING (PID $(cat "${BACKEND_PID}")) -> http://127.0.0.1:${BACKEND_PORT}"
  else
    echo "backend:  STOPPED (port ${BACKEND_PORT}: $([ -n "$(find_port_pids "${BACKEND_PORT}" || true)" ] && echo "IN USE" || echo "free"))"
  fi
  if is_running "${FRONTEND_PID}"; then
    echo "frontend: RUNNING (PID $(cat "${FRONTEND_PID}")) -> http://127.0.0.1:${FRONTEND_PORT}"
  else
    echo "frontend: STOPPED (port ${FRONTEND_PORT}: $([ -n "$(find_port_pids "${FRONTEND_PORT}" || true)" ] && echo "IN USE" || echo "free"))"
  fi
}

case "${1:-}" in
  start)   start_all ;;
  stop)    stop_all ;;
  restart)
    echo "Restarting: clearing ports ${BACKEND_PORT} and ${FRONTEND_PORT}..."
    stop_all
    start_all
    ;;
  status)  status_all ;;
  *)
    echo "Usage: $0 {start|stop|restart|status}"
    exit 1
    ;;
esac
