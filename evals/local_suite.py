"""Isolated Pi/MCP regression. Only the scoring stage opens the answer key."""
import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from audit import inputs, assets
from app import dispatch, worker, persistence as db, storage
from app.api import CaseDraft, store_case
from app.demo_case import DECLARATION_FIELDS
from app.rules.registry import import_b001_policy
from app.tools import ocr


@contextmanager
def service(cmd, port):
    proc = subprocess.Popen(cmd)
    try:
        for _ in range(200):
            if proc.poll() is not None:
                raise RuntimeError("service exited")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=.5):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise TimeoutError("service not ready")
        yield
    finally:
        proc.terminate()
        proc.wait(timeout=15)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def collect(row, pack, client):
    version = row["rule_version"]
    policy = import_b001_policy(pack / f"01_规则包/基础规则B001_{version}.json")
    declaration = {k: row["metadata"].get(k) for k in DECLARATION_FIELDS}
    pages = list(assets(pack, row))
    draft = CaseDraft(review_date=row["review_date"], declaration=declaration, materials=[
        {k: m[k] for k in ("material_id","role","page_index")} for m, _, _ in pages])
    created = store_case(draft, [data for _,data,_ in pages], "upload", {"merchant_id": None})
    rid = db.create_run(created["case_id"], uuid4().hex, policy)["run_id"]
    if not dispatch.publish_one(client):
        raise RuntimeError("missing outbox event")
    batches = client.xreadgroup(dispatch.GROUP,"suite",{dispatch.STREAM:">"},count=1,block=1000)
    mid, fields = batches[0][1][0]
    assert fields["run_id"] == rid
    worker.process(client, mid, fields)
    run = db.get_run(rid)
    facts, evidence = db.load_evidence(run,run["evidence_ids"] or [])
    events = [event["data"] for event in db.trace_rows(run)]
    return dict(unit=row["audit_unit_id"],version=version, policy=policy.sha256,
                declaration=declaration, date=row["review_date"], pages=created["material_sha256s"],
                run=rid,result=run["result"], events=events,
                facts=[f.model_dump(mode="json") for f in facts],
                evidence=[e.model_dump(mode="json") for e in evidence])


def predict(pack, out, cache):
    out.mkdir(parents=True, exist_ok=False)
    units = inputs(pack)
    if len(units)!=20 or len({u["audit_unit_id"] for u in units})!=20:
        raise ValueError("expected 20 distinct B001 inputs")
    digest = hashlib.sha256()
    for row in units:
        for _,_,sha in assets(pack,row):
            scene = (cache/(sha+".json")).read_bytes()
            if json.loads(scene).get("model") != ocr.MODEL:
                raise ValueError("incorrect OCR snapshot")
            digest.update(sha.encode()+scene)
    schema = "eval_"+uuid4().hex
    engine = create_engine(os.environ["AUDIT_DATABASE_URL"])
    with engine.begin() as c:
        c.execute(text(f"CREATE SCHEMA {schema}"))
    os.environ["AUDIT_DATABASE_URL"] = engine.url.update_query_dict(
        {"options":"-csearch_path="+schema}).render_as_string(hide_password=False)
    dispatch.STREAM = worker.STREAM = "audit."+schema
    os.environ.update(AUDIT_RULE_DIR=str(pack/"01_规则包"), AUDIT_VISION_MODE="ocr", AUDIT_EMBEDDING_MODE="local",
                      AUDIT_RUN_SECRET=uuid4().hex, AUDIT_S3_BUCKET="audit-eval", AUDIT_PORTAL_ONLY="0")
    command.upgrade(Config("backend/alembic.ini"),"head")
    client = dispatch.connect()
    worker.ensure_group(client)
    (out/"profile.json").write_text(json.dumps(dict(dataset="B001",schema=schema,ocr=ocr.PROFILE,
        snapshot=digest.hexdigest(),model="qwen3:4b",created=time.strftime("%Y-%m-%d %H:%M:%S"))))
    mcp = free_port()
    os.environ["AUDIT_MCP_URL"] = f"http://127.0.0.1:{mcp}/mcp"
    with service([sys.executable,__file__,"mcp",str(cache),str(mcp)],mcp):
        for mode in ("live","scripted"):
            pi = free_port()
            os.environ.update(AUDIT_MODEL_MODE=mode,AUDIT_PI_PORT=str(pi),AUDIT_PI_URL=f"http://127.0.0.1:{pi}")
            with service(["node","--experimental-strip-types","services/pi-runtime/src/server.ts"],pi), (
                    out/f"{mode}.jsonl").open("x") as file:
                for i,row in enumerate(units,1):
                    record = collect(row,pack,client)
                    print(mode,i,record["result"]["reason_code"],flush=True)
                    file.write(json.dumps(record,ensure_ascii=False)+"\n")
                    file.flush()


def frozen_server(cache, port):
    # Replay the raw text boxes only. Grouping, permissions, tools and the
    # decision engine run normally. The production server has no replay switch.
    import uvicorn
    from app.tools.mcp_server import app
    def scene(image, timeout):
        return json.loads((cache/(hashlib.sha256(image).hexdigest()+".json")).read_text())
    ocr.recognize = scene
    uvicorn.run(app,host="127.0.0.1",port=port,log_level="warning")


if __name__ == "__main__":
    if sys.argv[1:2] == ["mcp"]:
        frozen_server(Path(sys.argv[2]),int(sys.argv[3]))
    else:
        parser=argparse.ArgumentParser()
        for name in ("pack","out","cache"):
            parser.add_argument("--"+name,type=Path,required=True)
        args=parser.parse_args()
        predict(args.pack,args.out,args.cache)
