"""Opt-in portal integration against a private temporary PostgreSQL schema."""
import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app import accounts, api, persistence as db, portal

pytestmark = pytest.mark.skipif(os.getenv("PORTAL_TEST") != "1", reason="needs local PostgreSQL")


@pytest.fixture
def sandbox(monkeypatch):
    schema = "test_portal_" + uuid4().hex
    root = create_engine(os.environ["AUDIT_DATABASE_URL"])
    with root.begin() as c:
        c.execute(text(f"CREATE SCHEMA {schema}"))
    password = uuid4().hex
    try:
        url = root.url.update_query_dict({"options": "-csearch_path=" + schema})
        monkeypatch.setenv("AUDIT_DATABASE_URL", url.render_as_string(hide_password=False))
        db.engine.cache_clear()
        command.upgrade(Config(str(Path(__file__).resolve().parents[2]/"alembic.ini")), "head")
        with db.engine().begin() as c:
            assert c.scalar(text("select current_schema()")) == schema
            for name in ["one","two","admin"]:
                role = "reviewer" if name=="admin" else "merchant"
                c.execute(text("INSERT INTO users(id,username,name,role,password_hash) VALUES(:n,:n,:n,:r,:p)"),
                          dict(n=name,r=role,p=accounts.password_hash(password)))
                if role=="merchant":
                    c.execute(text("INSERT INTO merchants(id,user_id,shop_name,market) VALUES(:n,:n,:n,'Q')"),dict(n=name))
            c.execute(text("INSERT INTO cases(id,workspace,review_date,declaration,merchant_id) VALUES('c','demo',now(),'{}','one')"))
            c.execute(text("INSERT INTO policy_artifacts VALUES('hash','3.1','{}')"))
            for r in ["reject","ambiguous","error"]:
                c.execute(text("""INSERT INTO audit_runs(id,case_id,workspace,version,policy_sha256,idem_key,state,result)
                  VALUES(:r,'c','demo','3.1','hash',:r,:s,CAST(:j AS jsonb))"""),
                  dict(r=r,s="completed" if r!="error" else r,j=db.as_json({"label":r})))
            from types import SimpleNamespace
            portal.finished(c,dict(id="ambiguous",case_id="c",version="3.1"),
                            SimpleNamespace(label="ambiguous",applicability="applicable"))
        yield password
    finally:
        db.engine().dispose()
        db.engine.cache_clear()
        with root.begin() as c:
            c.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        root.dispose()


def test_portal(sandbox,monkeypatch):
    def login(name):
        client = TestClient(api.app,base_url="http://testserver")
        res = client.post("/api/auth/login",json=dict(username=name,password=sandbox))
        client.headers["Authorization"]="Bearer "+res.json()["token"]
        return client

    one,two,admin=map(login,["one","two","admin"])
    assert TestClient(api.app).get("/api/cases").status_code==401
    assert two.get("/api/cases/c").status_code==404
    assert not two.get("/api/portal/records?merchant=one").json()
    assert one.get("/api/portal/merchants").status_code==403
    assert len(admin.get("/api/portal/merchants").json())==2
    assert one.get("/api/cases/c").json()["shop_name"]=="one"
    data=dict(body="核对编号")
    assert two.post("/api/portal/appeals/reject",json=data).status_code==404
    assert one.post("/api/portal/appeals/reject",json=data).is_success
    assert one.post("/api/portal/appeals/reject",json=data).status_code==409
    assert len(admin.get("/api/portal/records?queue=pending").json())==2
    for r,decision in [("reject","pass"),("ambiguous","supplement")]:
        body=dict(data,decision=decision)
        assert one.post("/api/portal/reviews/"+r,json=body).status_code==403
        assert admin.post("/api/portal/reviews/"+r,json=body).is_success
        assert admin.post("/api/portal/reviews/"+r,json=body).status_code==409
    assert not admin.get("/api/portal/records?queue=pending").json()
    assert any(x["decision"]=="pass" and x["result"]["label"]=="reject" for x in one.get("/api/portal/records").json())
    saved=one.get("/api/cases/c").json()["runs"]
    assert any(r["decision"]=="pass" and r["label"]=="reject" for r in saved)
    assert one.get("/api/portal/notifications").json()[0]["shop_name"]=="one"
    assert admin.post("/api/portal/retry/error").is_success
    assert admin.post("/api/portal/retry/error").status_code==409
    ticket=dict(data,case_id="c",category="审核结果")
    assert two.post("/api/portal/tickets",json=ticket).status_code==404
    tid=one.post("/api/portal/tickets",json=ticket).json()["id"]
    path="/api/portal/tickets/"+tid
    assert two.post(path+"/reply",json=data).status_code==404
    assert admin.post(path+"/reply",json=data).is_success
    assert one.post(path+"/reply",json=data).is_success
    thread=admin.get("/api/portal/threads").json()[0]
    assert len(thread["messages"])==3
    assert thread["shop_name"]=="one" and thread["review_date"]
    assert admin.post(path+"/close").is_success
    assert one.post(path+"/reply",json=data).status_code==409
    assert one.get("/api/portal/threads").json()[0]["status"]=="closed"
    assert not two.get("/api/portal/notifications").json()
    assert portal.changes("one",0)[-1]["kind"]=="ticket"
    monkeypatch.setattr(api,"answer",lambda *args:dict(answer="测试",sources=[]))
    q=dict(question="附签在哪里？",auto=True)
    cid=one.post("/api/support/ask",json=q).json()["conversation_id"]
    q["conversation_id"]=cid
    assert two.post("/api/support/ask",json=q).status_code==404
    assert one.post("/api/support/ask",json=q).is_success
    assert len(one.get("/api/portal/threads").json()[0]["messages"])==4
    assert len(admin.get("/api/portal/threads").json())==1
    assert not two.get("/api/portal/threads").json()


def test_resubmission_and_worker(sandbox,monkeypatch):
    import base64
    import hashlib
    import json
    from unittest.mock import Mock
    from app import worker,dispatch

    if not os.environ.get("AUDIT_RULE_DIR"):
        pytest.skip("requires B001 bundle")
    client=TestClient(api.app)
    def switch(name):
        res=client.post("/api/auth/login",json=dict(username=name,password=sandbox))
        client.headers["Authorization"]="Bearer "+res.json()["token"]
    switch("admin")
    assert client.post("/api/portal/reviews/ambiguous",json=dict(body="补拍",decision="supplement")).is_success
    switch("one")
    png=base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
    monkeypatch.setattr(api,"require_upload_vision",lambda:None)
    monkeypatch.setattr(api.storage,"ensure_bucket",lambda:None)
    monkeypatch.setattr(api.storage,"put_png",lambda case,data:(hashlib.sha256(data).hexdigest(),"synthetic.png"))
    case=dict(review_date="2029-07-12",declaration=dict(market="Q"),materials=[
        dict(material_id="synthetic",role="package_photos",page_index=1)])
    res=client.post("/api/cases",data=dict(parent="ambiguous",case=json.dumps(case)),
                    files={"files":("synthetic.png",png,"image/png")})
    path="/api/cases/"+res.json()["case_id"]
    assert client.get(path).json()["parent_run_id"]=="ambiguous"
    run=client.post(path+"/runs",json=dict(rule_id="B001",rule_version="3.1"),headers={"Idempotency-Key":"first"})
    rid=run.json()["run_id"]
    stream=Mock()
    monkeypatch.setattr(dispatch,"engine",db.engine)
    monkeypatch.setenv("AUDIT_PORTAL_ONLY","1")
    assert dispatch.publish_one(stream)
    worker.process(stream,"example",dict(run_id=rid))
    assert client.get("/api/runs/"+rid+"/trace").status_code==403
    assert client.get("/api/portal/notifications").json()[0]["kind"]=="audit"
    switch("admin")
    assert client.get("/api/runs/"+rid+"/trace").json()["state"]=="completed"
    assert any(r["run_id"]==rid for r in client.get("/api/portal/records?queue=pending").json())
