"""Failure matrix exercising real PostgreSQL leases and a private Redis consumer group."""
import json
import os
import time
from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import text

from app import persistence as db, worker
from app.api import app
from app.contracts import Evidence, Fact
from app.dispatch import connect
from app.rules.registry import import_b001_policy
from app.scope import issue_token, verify_token
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif("AUDIT_TEST_BUNDLE" not in os.environ, reason="local databases and rule bundle required")


@pytest.fixture
def queued():
    policy = import_b001_policy(Path(os.environ["AUDIT_TEST_BUNDLE"]) / "01_规则包" / "基础规则B001_3.1.json")
    case, run = uuid4().hex, uuid4().hex
    db.create_case(case, date(2029, 1, 1), {"market": "EU"}, [])
    with db.engine().begin() as conn:
        conn.execute(text("INSERT INTO policy_artifacts VALUES (:sha,'3.1',CAST(:body AS jsonb)) ON CONFLICT DO NOTHING"),
                     {"sha": policy.sha256, "body": policy.model_dump_json()})
        conn.execute(text("""INSERT INTO audit_runs (id,case_id,workspace,version,policy_sha256,idem_key)
                              VALUES (:run,:case,'demo','3.1',:sha,:run)"""), {"run": run, "case": case, "sha": policy.sha256})
    return run


def expire(run):
    with db.engine().begin() as conn:
        conn.execute(text("UPDATE audit_runs SET lease_until=now()-interval '1 second' WHERE id=:id"), {"id": run["id"]})


@pytest.mark.parametrize("mode", ["signature", "deadline", "attempt", "lease", "terminal"])
def test_invalid_tool_capability(queued, mode):
    run = db.claim(queued)
    token = issue_token(run, int(time.time()) + (60 if mode != "deadline" else -1))
    if mode == "signature":
        token = token[:-1] + ("0" if token[-1] != "0" else "1")
    if mode == "attempt":
        expire(run)
        db.claim(queued)
    if mode == "lease":
        expire(run)
    if mode == "terminal":
        db.finish(run, worker.failed(run, "test_completion"))
    with pytest.raises(db.ScopeError, match="scope_forbidden"):
        verify_token(token)


def test_competing_worker_cannot_claim(queued):
    assert db.claim(queued)["attempt"] == 1
    assert db.claim(queued) is None


def test_stale_writer_cannot_append(queued):
    run = db.claim(queued)
    expire(run)
    assert db.claim(queued)["attempt"] == 2
    with pytest.raises(db.ScopeError, match="stale_attempt"):
        db.append_event(run, "late_event", {})
    assert "late_event" not in [e["event"] for e in db.read_events(queued, 0)]


@pytest.fixture
def stream(monkeypatch):
    redis = connect()
    name = f"audit.test.{uuid4().hex}"
    monkeypatch.setattr(worker, "STREAM", name)
    monkeypatch.setattr(worker, "GROUP", "test-workers")
    redis.xgroup_create(name, worker.GROUP, id="0", mkstream=True)
    yield redis
    redis.delete(name)


def delivery(redis, run_id):
    redis.xadd(worker.STREAM, {"run_id": run_id})
    return redis.xreadgroup(worker.GROUP, "consumer", {worker.STREAM: ">"}, count=1)[0][1][0]


def test_checkpoint_recovery_skips_collection(queued, stream, monkeypatch):
    run = db.claim(queued)
    with db.engine().begin() as conn:
        conn.execute(text("UPDATE cases SET declaration=CAST(:decl AS jsonb) WHERE id=:case"),
                     {"case": run["case_id"], "decl": db.as_json({
                         "market": "Q", "category": "桌面灯", "power_mode": "可充电", "declared_model": "A"})})
        for position, (material, role) in enumerate((("box", "package_photos"), ("auth", "certificate_pages"))):
            conn.execute(text("INSERT INTO materials VALUES (:case,:material,1,:position,:role,:sha,'unused')"),
                         {"case": run["case_id"], "material": material, "position": position, "role": role, "sha": "a"*64})
    ids = []
    for material, kind, value in (("box", "label_model", "WRONG"), ("auth", "certificate_number", "QLAB-000001")):
        eid = uuid4().hex
        item = Evidence(evidence_id=eid, run_id=queued, material_id=material, page_index=1, observation="已核对字段")
        fact = Fact(kind=kind, state="known", subject_id=material, value=value, evidence_ids=(eid,))
        db.save_evidence(run, f"inspect-{material}", item, [fact])
        ids.append(eid)
    db.checkpoint(run, ids)
    expire(run)
    monkeypatch.setattr(worker, "collect", lambda *_: pytest.fail("collector called during recovery"))
    worker.process(stream, *delivery(stream, queued))
    state = db.get_run(queued)
    assert state["attempt"] == 2
    assert (state["result"]["label"], state["result"]["reason_code"]) == ("reject", "label_model_mismatch")
    assert state["result"]["evidence_ids"] == [ids[0]]
    assert [e["event"] for e in db.read_events(queued, 0)].count("evidence_ready") == 1
    events = [e['data'] for e in db.read_events(queued,0)]
    restored = next(e for e in events if e['event_type']=='checkpoint_restored')
    assert restored['source_attempt']==1 and restored['attempt']==2 and restored['evidence_ids']==ids
    assert next(e for e in events if e['event_type']=='attempt_interrupted')['attempt']==1
    assert all(e['stage'] not in ('model','vision') for e in events)


def test_commit_before_ack_redelivery(queued, stream):
    msg = delivery(stream, queued)
    run = db.claim(queued)
    db.finish(run, worker.failed(run, "simulated_failure"))
    assert stream.xpending(worker.STREAM, worker.GROUP)["pending"] == 1
    worker.process(stream, *msg)
    assert stream.xpending(worker.STREAM, worker.GROUP)["pending"] == 0
    assert db.get_run(queued)["attempt"] == 1


def test_duplicate_messages_produce_one_terminal_event(queued, stream):
    for _ in range(2):
        worker.process(stream, *delivery(stream, queued))
    assert [e["event"] for e in db.read_events(queued, 0)].count("completed") == 1
    assert stream.xpending(worker.STREAM, worker.GROUP)["pending"] == 0


def test_resume_sse_reads_only_after_cursor(queued, stream):
    worker.process(stream, *delivery(stream, queued))
    client = TestClient(app)
    path = f"/api/runs/{queued}/events"
    auth = {"Authorization": "Bearer " + os.environ["AUDIT_API_TOKEN"]}
    resume = client.get(path, headers=auth | {"Last-Event-ID": "1"})
    assert resume.status_code == 200 and "id: 1\n" not in resume.text and "event: completed" in resume.text
    assert client.get(path, headers=auth | {"Last-Event-ID": str(db.get_run(queued)["next_seq"])}).text == ""


def test_unauthenticated_replay_is_denied(queued):
    assert TestClient(app).get(f"/api/runs/{queued}/events").status_code == 401
    assert TestClient(app).get(f"/api/runs/{queued}/trace?download=true").status_code == 401


def test_trace_export_filters_sse_equivalence_and_workspace(queued, stream, monkeypatch):
    worker.process(stream, *delivery(stream, queued))
    client = TestClient(app, headers={'Authorization':'Bearer '+os.environ['AUDIT_API_TOKEN']})
    path = '/api/runs/'+queued
    result = client.get(path+'/trace?download=true')
    assert 'attachment' in result.headers['content-disposition']
    report = result.json()
    assert report['prediction']['applicability']=='not_applicable'
    assert report['summary']['tool_calls']==0 and report['summary']['model_calls']==0
    assert report['summary']['duration_ms'] is not None and report['summary']['total_tokens'] is None
    events = report['events']
    assert events[-1]['seq']==report['last_seq']
    resumed = client.get(path+'/events',headers={'Last-Event-ID':'1'}).text
    assert [json.loads(line[6:]) for line in resumed.splitlines() if line.startswith('data: ')] == events[1:]
    subset = client.get(path+'/trace?attempt=1&stage=rule&status=ok&event_type=rule_decided').json()
    assert len(subset['events'])==1 and subset['events'][0]['event_type']=='rule_decided'
    assert client.get(path+'/trace?attempt=9').json()['events']==[]
    monkeypatch.setattr(db,'WORKSPACE','other')
    assert client.get(path+'/trace').status_code==404
    assert client.get(path+'/events').status_code==404
