#!/usr/bin/env bash
set -euo pipefail

APP_ROOT="${APP_ROOT:-/app}"
VENV_PATH="${VENV_PATH:-/opt/venv}"
BACKEND_PORT="${BACKEND_PORT:-8000}"

# This deployment is a public synthetic demo, never a production student service.
export APP_ENV="${APP_ENV:-demo}"
export DEMO_MODE="${DEMO_MODE:-true}"
export ADMIN_USERNAME="${ADMIN_USERNAME:-demo-admin}"
export ADMIN_PASSWORD="${ADMIN_PASSWORD:-$(python -c 'import secrets; print(secrets.token_urlsafe(32))')}"
export SECRET_KEY="${SECRET_KEY:-$(python -c 'import secrets; print(secrets.token_urlsafe(48))')}"
export DATABASE_URL="${DATABASE_URL:-sqlite+aiosqlite:////tmp/iran-tutor-demo.sqlite3}"
export LLM_BASE_URL="${LLM_BASE_URL:-http://127.0.0.1:9/v1}"
export LLM_API_KEY="${LLM_API_KEY:-demo-not-a-secret}"
export VISION_MODEL_A="${VISION_MODEL_A:-demo-vision-a}"
export VISION_MODEL_B="${VISION_MODEL_B:-demo-vision-b}"
export VISION_MODEL_PRIMARY="${VISION_MODEL_PRIMARY:-demo-vision}"
export TUTOR_MODEL="${TUTOR_MODEL:-demo-tutor}"
export SPEECH_TO_TEXT_MODEL="${SPEECH_TO_TEXT_MODEL:-demo-speech}"
export SMS_PROVIDER="${SMS_PROVIDER:-demo}"
export PAYMENT_PROVIDER="${PAYMENT_PROVIDER:-demo}"
export RATE_LIMIT_ENABLED="${RATE_LIMIT_ENABLED:-true}"
export CSRF_ENFORCEMENT="${CSRF_ENFORCEMENT:-on}"
export TRUSTED_PROXY_HOPS="${TRUSTED_PROXY_HOPS:-1}"
export CSRF_ALLOWED_ORIGINS="${CSRF_ALLOWED_ORIGINS:-}"
# Set CSRF_ALLOWED_ORIGINS to the exact public URL(s), e.g. https://app.example.com.
# TRUSTED_PROXY_HOPS remains for client-IP handling; CSRF never trusts X-Forwarded-Host.
export ALLOWED_HOSTS="${ALLOWED_HOSTS:-*.onrender.com,localhost,127.0.0.1}"
export BACKEND_ORIGIN="http://127.0.0.1:${BACKEND_PORT}"

cd "$APP_ROOT/backend"
"$VENV_PATH/bin/uvicorn" app.main:app --host 127.0.0.1 --port "$BACKEND_PORT" &
backend_pid=$!
frontend_pid=""

cleanup() {
  if [[ -n "$frontend_pid" ]]; then
    kill "$frontend_pid" 2>/dev/null || true
  fi
  kill "$backend_pid" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Do not serve the web app until the API (including demo DB setup) is ready.
backend_ready=0
for ((attempt = 1; attempt <= 60; attempt++)); do
  if ! kill -0 "$backend_pid" 2>/dev/null; then
    printf 'Backend exited before becoming ready.\n' >&2
    exit 1
  fi
  if python - "$BACKEND_PORT" <<'PY'
import sys
from urllib.request import urlopen

try:
    with urlopen(f"http://127.0.0.1:{sys.argv[1]}/health", timeout=1) as response:
        if response.status != 200:
            raise SystemExit(1)
except Exception:
    raise SystemExit(1)
PY
  then
    backend_ready=1
    printf 'Backend health check passed after %s seconds.\n' "$attempt" >&2
    break
  fi
  sleep 1
done
if [[ "$backend_ready" -ne 1 ]]; then
  printf 'Backend did not become healthy within 60 seconds; refusing to start frontend.\n' >&2
  exit 1
fi

cd "$APP_ROOT/frontend"
PORT="${PORT:-10000}" HOSTNAME=0.0.0.0 node server.js &
frontend_pid=$!

wait -n "$backend_pid" "$frontend_pid"
