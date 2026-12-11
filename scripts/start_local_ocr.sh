#!/usr/bin/env bash
# Mac showcase profile: real page recognition and local Chinese semantic search.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# != 1 || "$(uname -s)" != Darwin ]]; then
  echo "Usage on macOS: bash scripts/start_local_ocr.sh /path/to/student-bundle" >&2
  exit 2
fi
if [[ ! -d "$1/01_规则包" ]]; then echo "Missing rule directory: $1/01_规则包" >&2; exit 2; fi
uv sync --project backend --python 3.12 --locked
python=backend/.venv/bin/python
uv pip install --python "$python" -r backend/app/retrieval/requirements-local.txt
export PYTHONPATH=backend
export AUDIT_EMBEDDING_DIR="${AUDIT_EMBEDDING_DIR:-$PWD/local-data/bge-small-zh-v1.5}"
export AUDIT_OCR_BIN="${AUDIT_OCR_BIN:-$PWD/local-data/bin/vision}"
export AUDIT_EMBEDDING_MODE=local AUDIT_VISION_MODE=ocr TOKENIZERS_PARALLELISM=false
mkdir -p "$AUDIT_EMBEDDING_DIR" "$(dirname "$AUDIT_OCR_BIN")"
"$python" - <<'PY'
import hashlib
import os
from pathlib import Path
import shutil
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from app.retrieval.local_model import MODEL_FILES, MODEL_ID, REVISION

for name, digest in MODEL_FILES.items():
    destination = Path(os.environ["AUDIT_EMBEDDING_DIR"]) / name
    if destination.exists() and hashlib.sha256(destination.read_bytes()).hexdigest() == digest:
        continue
    filename = ("onnx/" if name.endswith(".onnx") else "") + name
    url = f"https://huggingface.co/{MODEL_ID}/resolve/{REVISION}/{filename}"
    with NamedTemporaryFile(dir=destination.parent, delete=False) as staged:
        temp = Path(staged.name)
        try:
            with urlopen(url, timeout=90) as response:
                shutil.copyfileobj(response, staged)
            staged.flush()
            if hashlib.sha256(temp.read_bytes()).hexdigest() != digest:
                raise ValueError(f"{name}: checksum mismatch")
            temp.replace(destination)
        finally:
            temp.unlink(missing_ok=True)
PY
if [[ ! -x "$AUDIT_OCR_BIN" || backend/app/tools/native/vision.swift -nt "$AUDIT_OCR_BIN" ]]; then
  swiftc -O backend/app/tools/native/vision.swift -o "$AUDIT_OCR_BIN"
fi
npm ci --prefix services/pi-runtime
docker compose up -d --wait
exec bash scripts/start_pilot.sh "$1"
