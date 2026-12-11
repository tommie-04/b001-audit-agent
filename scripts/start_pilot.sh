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
export AUDIT_RULE_DIR="$bundle/01_规则包"
export PYTHONPATH=backend
python=backend/.venv/bin/python

if [[ "$AUDIT_MODEL_MODE" == "live" ]]; then
  required=(PI_MODEL PI_API_KEY)
  if [[ "${AUDIT_VISION_MODE:-live}" == "live" ]]; then required+=(VISION_MODEL VISION_BASE_URL VISION_API_KEY); fi
  if [[ "${AUDIT_EMBEDDING_MODE:-live}" == "live" ]]; then required+=(EMBEDDING_MODEL EMBEDDING_BASE_URL EMBEDDING_API_KEY); fi
  for key in "${required[@]}"; do
    if [[ -z "${!key:-}" ]]; then echo "Missing configuration: $key" >&2; exit 2; fi
  done
fi
"$python" -m alembic -c backend/alembic.ini upgrade head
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

"$python" -m uvicorn app.tools.mcp_server:app --host 127.0.0.1 --port "${AUDIT_MCP_PORT:-8002}" & pids+=("$!")
node --experimental-strip-types services/pi-runtime/src/server.ts & pids+=("$!")
"$python" -m uvicorn app.api:app --host 127.0.0.1 --port "${AUDIT_API_PORT:-8000}" & pids+=("$!")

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
