import logging
import json
import os
import time
from datetime import date
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import ValidationError

from app import intake, persistence as db, storage, trace
from app.demo_case import read_demo
from app.tools import ocr
from app.support.answers import Ask, answer
from app.png import valid_png, MAX_BYTES as MAX_IMAGE_BYTES
from app.contracts import Contract, Declaration, MaterialRole, NonEmpty, PageIndex, RuleVersion
from app.rules.registry import import_b001_policy

from app import accounts, portal
from app.accounts import Access, check_case, require

app = FastAPI()
app.include_router(accounts.router)
app.include_router(portal.router)
log = logging.getLogger(__name__)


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


def read_run(run_id, access):
    try:
        run = db.get_run(run_id)
        if access["merchant_id"]:
            check_case(access,run["case_id"])
        return run
    except LookupError as exc:
        raise HTTPException(404, "run_not_found") from exc


@app.get("/health")
def health():
    mode = os.environ.get("AUDIT_MODEL_MODE", "scripted")
    return {"model_mode": mode, "vision_mode": os.getenv("AUDIT_VISION_MODE") or "scripted",
            "embedding_mode": os.getenv("AUDIT_EMBEDDING_MODE") or mode}


@app.get('/api/cases')
def list_cases(access: Access, page: int = Query(1, ge=1, le=1000000), size: int = Query(20, ge=1, le=100)):
    return db.case_history(page=page, size=size, merchant=access["merchant_id"])


@app.get('/api/cases/{case_id}')
def case_detail(case_id: str, access: Access):
    try:
        return db.case_history(case_id, merchant=access["merchant_id"])
    except LookupError as exc:
        raise HTTPException(404, 'case_not_found') from exc


def require_upload_vision():
    if os.getenv('AUDIT_VISION_MODE') != 'ocr' or not ocr.available():
        raise HTTPException(503, 'local_ocr_required')


@app.post('/api/intake/pdf')
def pdf_pages(access: Access, file: UploadFile, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    return {'pages': intake.render_pdf(file.file.read(MAX_IMAGE_BYTES + 1))}


@app.post('/api/intake/suggest')
def suggest_fields(access: Access, file: UploadFile, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    return intake.suggest(file.file.read(MAX_IMAGE_BYTES + 1))


@app.post("/api/cases", status_code=201)
def create_case(
    access: Access,
    case: Annotated[str, Form()],
    parent: Annotated[str | None, Form()] = None,
    files: Annotated[list[UploadFile] | None, File()] = None,
):
    require(access,"merchant")
    if parent:
        original = read_run(parent,access)
        reviews = portal.records(access, case_id=original["case_id"])
        current = next(r for r in reviews if r["run_id"]==parent)
        can_resubmit = current["decision"] in ("supplement","reject") or (
            not current["origin"] and (original["result"] or {}).get("label")=="reject")
        if not can_resubmit:
            raise HTTPException(409,"not_resubmittable")
    try:
        draft = CaseDraft.model_validate_json(case)
    except ValidationError as exc:
        raise HTTPException(422, "invalid_case") from exc
    files = files or []
    if not 1 <= len(files) <= 8 or len(files) != len(draft.materials):
        raise HTTPException(422, 'material_count_or_page_mismatch')
    roles, pages = {}, set()
    for item in draft.materials:
        mid = item.material_id
        page = (mid, item.page_index)
        if (len(mid) > 128 or '/' in mid or mid in ('.', '..') or item.page_index > 2147483647
                or page in pages or roles.setdefault(mid, item.role) != item.role):
            raise HTTPException(422, 'material_count_or_page_mismatch')
        pages.add(page)

    images = [uploaded.file.read(MAX_IMAGE_BYTES + 1) for uploaded in files]
    return store_case(draft, images, 'upload',access,parent)


def store_case(draft, images, source,access,parent=None):
    if any(not valid_png(data) for data in images):
        raise HTTPException(422, "invalid_png")
    if source == 'upload':
        require_upload_vision()
    case_id = uuid4().hex
    stored, attempted = [], set()
    writing_case = False
    try:
        storage.ensure_bucket()
        for position, (item, data) in enumerate(zip(draft.materials, images, strict=True)):
            attempted.add(storage.png_key(case_id, data))
            digest, key = storage.put_png(case_id, data)
            stored.append(item.model_dump() | {'case_id': case_id, 'position': position, 'sha256': digest, 'object_key': key})
        writing_case = True
        db.create_case(case_id, draft.review_date, draft.declaration.model_dump(mode='json'), stored, source,access["merchant_id"],parent)
    except Exception as exc:
        # A lost commit acknowledgement is not proof of rollback. Fail closed.
        try:
            unused = db.unused_objects(attempted) if writing_case else attempted
            for key in unused:
                try:
                    storage.remove_png(key)
                except Exception:
                    log.warning('Failed to clean an upload for case %s', case_id)
        except Exception:
            log.warning('Upload cleanup incomplete for case %s', case_id)
        raise HTTPException(503, 'case_storage_failed') from exc
    return {"case_id": case_id, "material_sha256s": [item["sha256"] for item in stored]}


@app.post("/api/demo/cases/90mm", status_code=201)
def create_demo_case(access: Access):
    require(access,"merchant")
    try:
        case, images = read_demo(Path(os.environ["AUDIT_RULE_DIR"]).parent)
    except (OSError, StopIteration, KeyError, ValueError) as exc:
        raise HTTPException(503, "demo_bundle_unavailable") from exc
    return store_case(CaseDraft.model_validate(case), images, 'demo',access) | case


@app.post("/api/cases/{case_id}/runs", status_code=202)
def create_run(case_id: str, draft: RunDraft, access: Access, idempotency_key: Annotated[str, Header(min_length=1, max_length=128)]):
    require(access,"merchant")
    check_case(access, case_id)
    idempotency_key = (access["merchant_id"] or "test")+":"+idempotency_key
    if db.case_source(case_id) == 'upload':
        require_upload_vision()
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
    run = read_run(run_id, access)
    facts, evidence = db.load_evidence(run, run["evidence_ids"] or [])
    return {
        "run_id": run_id, "case_id": run["case_id"], "state": run["state"], "result": run["result"],
        "facts": [fact.model_dump(mode="json") for fact in facts],
        "evidence": [entry.model_dump(mode="json") for entry in evidence],
    }


@app.get("/api/runs/{run_id}/materials/{material_id}")
def get_material(run_id: str, material_id: str, access: Access, page_index: int | None = None):
    run = read_run(run_id, access)
    try:
        material = db.material_for(run, material_id, page_index)
    except db.ScopeError as exc:
        raise HTTPException(404, "material_not_found") from exc
    return Response(storage.read_png(material), media_type="image/png")


@app.get('/api/runs/{run_id}/trace')
def get_trace(run_id: str, access: Access, response: Response, event_type: str | None = None,
              stage: str | None = None, status: str | None = None,
              attempt: int | None = Query(None, ge=0), download: bool = False):
    run = read_run(run_id, access)
    require(access,"reviewer")
    events = [trace.public_event(run_id, row) for row in db.trace_rows(run)]
    filters = dict(event_type=event_type, stage=stage, status=status, attempt=attempt)
    selected = [e for e in events if all(v is None or e[k] == v for k,v in filters.items())]
    case = db.case_history(run['case_id'])
    response.headers['Cache-Control'] = 'private, no-store'
    if download:
        response.headers['Content-Disposition'] = f'attachment; filename="trace-{trace.identifier(run_id)}.json"'
    return dict(schema_version=2, trace_id=run_id, run_id=run_id, case_id=run['case_id'],
                input={'review_date':case['review_date'], 'source':case['source'],
                       'materials':[dict(m, material_id=trace.identifier(m['material_id'])) for m in case['materials']]},
                rule_id='B001', rule_version=run['version'], policy_sha256=run['policy_sha256'],
                state=run['state'], prediction=trace.safe(run['result']) if run['result'] else None,
                summary=trace.summary(events), events=selected, last_seq=run['next_seq'])


@app.get("/api/runs/{run_id}/events")
def get_events(run_id: str, access: Access, last_event_id: Annotated[int, Header(ge=0)] = 0):
    read_run(run_id, access)

    def events():
        after = last_event_id
        while True:
            for row in db.read_events(run_id, after):
                after = row["seq"]
                event = trace.public_event(run_id, row)
                if access["merchant_id"]:
                    event = {k:event.get(k) for k in ("stage","status","timestamp")}
                data = json.dumps(event, ensure_ascii=False)
                yield f"id: {after}\nevent: {row['event']}\ndata: {data}\n\n"
            current = read_run(run_id, access)
            if current["state"] in db.TERMINAL and after >= current["next_seq"]:
                return
            time.sleep(0.25)

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.post("/api/support/ask")
def support_ask(draft: Ask, access: Access):
    if draft.run_id and draft.version:
        raise HTTPException(422, "case_version_is_fixed")
    run = read_run(draft.run_id,access) if draft.run_id else None
    if run and (run["state"] != "completed" or not run["result"]):
        raise HTTPException(409, "audit_not_complete")
    try:
        result = answer(draft, run)
    except Exception as exc:
        log.warning("support_unavailable: %s", type(exc).__name__)
        raise HTTPException(503, "support_index_unavailable") from exc
    if access["merchant_id"]:
        return portal.save_chat(access,draft,result)
    return result


@app.get("/api/evaluations")
def evaluations(access: Access, response: Response):
    """Only local, anonymized suite reports. No query-controlled paths."""
    require(access, "reviewer")
    response.headers["Cache-Control"] = "no-store"
    folder = Path(__file__).resolve().parents[2] / "runs/evaluations"
    reports = []
    for path in sorted(folder.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)[:10]:
        if path.is_symlink() or path.stat().st_size > 5_000_000:
            continue
        try:
            result = json.loads(path.read_text())
            if isinstance(result,dict) and result.get("dataset") == "B001" and {"groups","created","rag"} <= result.keys():
                reports.append(result)
        except (OSError,ValueError):
            continue
    return reports
