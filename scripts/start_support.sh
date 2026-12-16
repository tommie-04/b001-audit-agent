#!/usr/bin/env bash
# Local retrieval-only session. Use start_pilot.sh instead for audit workers.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${1:?Pass the path to the student bundle}"
export AUDIT_RULE_DIR="$1/01_规则包" PYTHONPATH=backend
export AUDIT_EMBEDDING_DIR="$PWD/local-data/bge-small-zh-v1.5"
export AUDIT_EMBEDDING_MODE=local
set -a
source .env.example
set +a
export SUPPORT_LLM=off
python=backend/.venv/bin/python
"$python" -m alembic -c backend/alembic.ini upgrade head
"$python" -m app.accounts
"$python" -m app.retrieval.index --rule-dir "$AUDIT_RULE_DIR"
"$python" -m app.support.index
"$python" -m uvicorn app.api:app --host 127.0.0.1 --port 8000 &
api=$!
trap 'kill "$api" 2>/dev/null || true' EXIT
(cd frontend && exec env -i PATH="$PATH" HOME="$HOME" node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort)
