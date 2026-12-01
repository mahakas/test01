#!/usr/bin/env bash
# Run the offline demo through the approved Sandbox preview ports.
# Set NEXT_ALLOWED_DEV_ORIGINS to the hostname (no scheme) of the preview URL.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export BACKEND_HOST=0.0.0.0
export BACKEND_PORT=13381
export FRONTEND_HOST=0.0.0.0
export FRONTEND_PORT=13380
export NEXT_ALLOWED_DEV_ORIGINS="${NEXT_ALLOWED_DEV_ORIGINS:-13380-iwg34ekcv8dx9hxww2aug-a9c4940f.us2.manus.computer}"
exec bash "$ROOT/scripts/run-live-demo.sh"
