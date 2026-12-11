import hmac
import json
import os
import time
from datetime import date
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import ValidationError

from app import persistence as db, storage
from app.demo_case import read_demo
from app.contracts import Contract, Declaration, MaterialRole, NonEmpty, PageIndex, RuleVersion
from app.rules.registry import import_b001_policy

app = FastAPI()
PNG_HEADER = b"\x89PNG\r\n\x1a\n"
MAX_IMAGE_BYTES = 10 * 1024 * 1024


class CaseMaterial(Contract):
    material_id: NonEmpty
    role: MaterialRole
    page_index: PageIndex


class CaseDraft(Contract):
    review_date: date
    declaration: Declaration
    materials: tuple[CaseMaterial, ...]


class RunDraft(Contract):
    rule_id: Literal["B001"]
    rule_version: RuleVersion


def require_access(authorization: Annotated[str | None, Header()] = None):
    expected = f"Bearer {os.environ['AUDIT_API_TOKEN']}"
    if not hmac.compare_digest((authorization or "").encode(), expected.encode()):
        raise HTTPException(401, "unauthorized")


Access = Annotated[None, Depends(require_access)]


def read_run(run_id):
    try:
        return db.get_run(run_id)
    except LookupError as exc:
        raise HTTPException(404, "run_not_found") from exc


@app.get("/health")
def health():
    mode = os.environ.get("AUDIT_MODEL_MODE", "scripted")
    return {"model_mode": mode, "vision_mode": os.getenv("AUDIT_VISION_MODE") or mode,
            "embedding_mode": os.getenv("AUDIT_EMBEDDING_MODE") or mode}


@app.post("/api/cases", status_code=201)
def create_case(
    access: Access,
    case: Annotated[str, Form()],
    files: Annotated[list[UploadFile] | None, File()] = None,
):
    try:
        draft = CaseDraft.model_validate_json(case)
    except ValidationError as exc:
        raise HTTPException(422, "invalid_case") from exc
    files = files or []
    keys = {(m.material_id, m.page_index) for m in draft.materials}
    if len(files) > 8 or len(files) != len(draft.materials) or len(keys) != len(draft.materials):
        raise HTTPException(422, "material_count_or_page_mismatch")

    images = [uploaded.file.read(MAX_IMAGE_BYTES + 1) for uploaded in files]
    return store_case(draft, images)


def store_case(draft, images):
    if any(not data.startswith(PNG_HEADER) or len(data) > MAX_IMAGE_BYTES for data in images):
        raise HTTPException(422, "invalid_png")
    case_id = uuid4().hex
    storage.ensure_bucket()
    stored = []
    for position, (item, data) in enumerate(zip(draft.materials, images, strict=True)):
        digest, key = storage.put_png(case_id, data)
        stored.append(item.model_dump() | {"case_id": case_id, "position": position, "sha256": digest, "object_key": key})
    db.create_case(case_id, draft.review_date, draft.declaration.model_dump(mode="json"), stored)
    return {"case_id": case_id, "material_sha256s": [item["sha256"] for item in stored]}


@app.post("/api/demo/cases/90mm", status_code=201)
def create_demo_case(access: Access):
    try:
        case, images = read_demo(Path(os.environ["AUDIT_RULE_DIR"]).parent)
    except (OSError, StopIteration, KeyError, ValueError) as exc:
        raise HTTPException(503, "demo_bundle_unavailable") from exc
    return store_case(CaseDraft.model_validate(case), images) | case


@app.post("/api/cases/{case_id}/runs", status_code=202)
def create_run(case_id: str, draft: RunDraft, access: Access, idempotency_key: Annotated[str, Header(min_length=1, max_length=128)]):
    path = Path(os.environ["AUDIT_RULE_DIR"]) / f"基础规则B001_{draft.rule_version}.json"
    try:
        policy = import_b001_policy(path)
    except (OSError, ValueError, KeyError) as exc:
        raise HTTPException(503, "policy_unavailable") from exc
    if policy.version != draft.rule_version:
        raise HTTPException(503, "policy_unavailable")
    try:
        return db.create_run(case_id, idempotency_key, policy)
    except db.ScopeError as exc:
        raise HTTPException(409, "idempotency_conflict") from exc
    except LookupError as exc:
        raise HTTPException(404, "case_not_found") from exc


@app.get("/api/runs/{run_id}")
def get_run(run_id: str, access: Access):
    run = read_run(run_id)
    facts, evidence = db.load_evidence(run, run["evidence_ids"] or [])
    return {
        "run_id": run_id, "case_id": run["case_id"], "state": run["state"], "result": run["result"],
        "facts": [fact.model_dump(mode="json") for fact in facts],
        "evidence": [entry.model_dump(mode="json") for entry in evidence],
    }


@app.get("/api/runs/{run_id}/materials/{material_id}")
def get_material(run_id: str, material_id: str, access: Access, page_index: int | None = None):
    run = read_run(run_id)
    try:
        material = db.material_for(run, material_id, page_index)
    except db.ScopeError as exc:
        raise HTTPException(404, "material_not_found") from exc
    return Response(storage.read_png(material), media_type="image/png")


@app.get("/api/runs/{run_id}/events")
def get_events(run_id: str, access: Access, last_event_id: Annotated[int, Header(ge=0)] = 0):
    read_run(run_id)

    def events():
        after = last_event_id
        while True:
            for row in db.read_events(run_id, after):
                after = row["seq"]
                data = json.dumps(row["data"], ensure_ascii=False)
                yield f"id: {after}\nevent: {row['event']}\ndata: {data}\n\n"
            current = read_run(run_id)
            if current["state"] in db.TERMINAL and after >= current["next_seq"]:
                return
            time.sleep(0.25)

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})
