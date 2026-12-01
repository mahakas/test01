#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Run the offline DEMO profile (SQLite + synthetic data, no external APIs)
# as a two-process live stack:
#   * backend  : FastAPI / uvicorn   (default 127.0.0.1:8000)
#   * frontend : Next.js dev server  (default 127.0.0.1:3000)
#
# Loopback-only by default. Do not expose this synthetic demo to untrusted users;
# explicitly overriding either host may make the service reachable off-machine.
#
# Usage:
#   ./scripts/run-live-demo.sh
#   FRONTEND_PORT=8080 BACKEND_PORT=9000 ./scripts/run-live-demo.sh
#   PUBLIC_ORIGIN=https://NAME-3000.app.github.dev ./scripts/run-live-demo.sh
#     ^ when the browser reaches the app through a forwarded port (GitHub Codespaces,
#       VS Code Remote, SSH tunnel): lets cookie-session saves pass the CSRF origin
#       check and unblocks Next.js dev HMR for that host.
#
# Everything it creates (backend/.env, backend/.venv, node_modules,
# backend/demo.sqlite3, frontend/.next) is already git-ignored.
# ---------------------------------------------------------------------------
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

BACKEND_HOST="${BACKEND_HOST:-127.0.0.1}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_HOST="${FRONTEND_HOST:-127.0.0.1}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"
# Exact browser origin when the page is NOT opened as http://HOST:PORT directly
# (port forwarding / reverse proxy). Empty = direct loopback access.
PUBLIC_ORIGIN="${PUBLIC_ORIGIN:-}"
PUBLIC_HOST="${PUBLIC_ORIGIN#*://}"   # scheme stripped for Next.js allowedDevOrigins
PUBLIC_HOST="${PUBLIC_HOST%/}"

echo "==> repo: $ROOT"
if [ -z "$PUBLIC_ORIGIN" ] && [ -z "${CSRF_ALLOWED_ORIGINS:-}" ]; then
  echo "==> note: if you open the app through a forwarded port (Codespaces / remote dev),"
  echo "    restart with PUBLIC_ORIGIN=https://<name>-${FRONTEND_PORT}.app.github.dev"
  echo "    so cookie-session saves pass the CSRF origin check."
fi

# --- backend: env, venv, deps ---------------------------------------------
cd "$ROOT/backend"
if [ ! -f .env ]; then
  cp .env.demo.example .env
  echo "==> created backend/.env from .env.demo.example (demo mode, SQLite)"
fi
python3 "$ROOT/backend/app/core/demo_setup.py" "$ROOT/backend/.env"

if [ ! -x .venv/bin/python ]; then
  echo "==> creating backend/.venv and installing requirements"
  python3 -m venv .venv
  ./.venv/bin/python -m pip install --quiet --require-hashes -r requirements.lock
fi

# --- frontend: deps --------------------------------------------------------
cd "$ROOT/frontend"
if [ ! -d node_modules ]; then
  echo "==> installing frontend dependencies (npm ci)"
  npm ci --no-audit --no-fund
fi

# --- run both processes ----------------------------------------------------
pids=()
cleanup() {
  echo
  echo "==> stopping live demo"
  for pid in "${pids[@]:-}"; do
    kill "$pid" 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

cd "$ROOT/backend"
echo "==> backend  http://${BACKEND_HOST}:${BACKEND_PORT}  (docs at /docs)"
# An exported value overrides backend/.env; only export when we have something,
# so a CSRF_ALLOWED_ORIGINS already configured in .env is never blanked out.
if [ -n "$PUBLIC_ORIGIN" ]; then
  export CSRF_ALLOWED_ORIGINS="${CSRF_ALLOWED_ORIGINS:-$PUBLIC_ORIGIN}"
  echo "==> CSRF allowed origin: ${CSRF_ALLOWED_ORIGINS}"
fi
./.venv/bin/python -m uvicorn app.main:app --host "$BACKEND_HOST" --port "$BACKEND_PORT" &
pids+=("$!")

cd "$ROOT/frontend"
echo "==> frontend http://${FRONTEND_HOST}:${FRONTEND_PORT}"
BACKEND_ORIGIN="http://127.0.0.1:${BACKEND_PORT}" \
  NEXT_ALLOWED_DEV_ORIGINS="${NEXT_ALLOWED_DEV_ORIGINS:-$PUBLIC_HOST}" \
  npx next dev --hostname "$FRONTEND_HOST" --port "$FRONTEND_PORT" &
pids+=("$!")

wait
