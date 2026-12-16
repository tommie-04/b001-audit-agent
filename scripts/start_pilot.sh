#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
if [[ $# -ne 1 ]]; then
  echo "Usage: bash scripts/start_pilot.sh /path/to/student-bundle" >&2
  exit 2
fi
bundle="$(cd "$1" && pwd)"
set -a
source "${AUDIT_ENV_FILE:-.env.example}"
set +a
export AUDIT_VISION_MODE=ocr AUDIT_EMBEDDING_MODE=local SUPPORT_LLM=ollama
export AUDIT_EMBEDDING_DIR="${AUDIT_EMBEDDING_DIR:-$PWD/local-data/bge-small-zh-v1.5}"
export AUDIT_RULE_DIR="$bundle/01_规则包"
export PYTHONPATH=backend
export AUDIT_STREAM="${AUDIT_STREAM:-audit.portal.runs}" AUDIT_PORTAL_ONLY=1
python=backend/.venv/bin/python

if [[ "$AUDIT_MODEL_MODE" == live ]]; then
  ollama show qwen3:4b >/dev/null || { echo 'Start Ollama and pull qwen3:4b' >&2; exit 2; }
fi
curl -fsS --noproxy '*' http://127.0.0.1:58080/health >/dev/null || { echo 'Start the OCR container' >&2; exit 2; }
"$python" -m alembic -c backend/alembic.ini upgrade head
"$python" -m app.accounts
"$python" -m app.retrieval.index --rule-dir "$AUDIT_RULE_DIR"

pids=()
cleanup() {
  if [[ ${#pids[@]} -gt 0 ]]; then
    kill "${pids[@]}" 2>/dev/null || true
    wait "${pids[@]}" 2>/dev/null || true
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

api_flags=()
mcp_flags=()
if [[ "${AUDIT_DEV_RELOAD:-0}" == 1 ]]; then
  api_flags=(--reload --reload-dir backend/app)
  mcp_flags=(--reload --reload-dir backend/app/tools)
fi
"$python" -m uvicorn app.tools.mcp_server:app ${mcp_flags[@]+"${mcp_flags[@]}"} --host 127.0.0.1 --port "${AUDIT_MCP_PORT:-8002}" & pids+=("$!")
node --experimental-strip-types services/pi-runtime/src/server.ts & pids+=("$!")
"$python" -m uvicorn app.api:app ${api_flags[@]+"${api_flags[@]}"} --host 127.0.0.1 --port "${AUDIT_API_PORT:-8000}" & pids+=("$!")

"$python" - <<'PY'
import os
import socket
import time
from urllib.parse import urlsplit

ports = [
    int(os.environ.get("AUDIT_API_PORT", "8000")),
    urlsplit(os.environ["AUDIT_PI_URL"]).port,
    urlsplit(os.environ["AUDIT_MCP_URL"]).port,
]
for port in ports:
    for attempt in range(80):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                break
        except OSError:
            time.sleep(0.1)
    else:
        raise SystemExit(f"Local service did not start on {port}")
PY
"$python" -m app.dispatch & pids+=("$!")
"$python" -m app.worker & pids+=("$!")

if [[ "${AUDIT_WORKBENCH:-0}" == 1 ]]; then
  # Never pass the backend's credential environment to frontend tooling.
  (cd frontend && exec env -i PATH="$PATH" HOME="$HOME" \
      AUDIT_BACKEND_URL="http://127.0.0.1:${AUDIT_API_PORT:-8000}" \
      node node_modules/vite/bin/vite.js --host 127.0.0.1 --port "${AUDIT_UI_PORT:-5173}" --strictPort) &
  pids+=("$!")
fi

while true; do
  for pid in "${pids[@]}"; do
    if ! kill -0 "$pid" 2>/dev/null; then
      wait "$pid"
      echo "Pilot service stopped unexpectedly" >&2
      exit 1
    fi
  done
  sleep 1
done
