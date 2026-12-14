from datetime import date
import os
from pathlib import Path
import time
from uuid import uuid4

import pytest
from sqlalchemy import text

from app import persistence as db
from app.contracts import Evidence, Fact
from app.rules.registry import import_b001_policy
from app.tools import mcp_server as mcp
from app.tools.vision import ImageRead

pytestmark = pytest.mark.skipif("AUDIT_TEST_BUNDLE" not in os.environ, reason="requires local PostgreSQL and pack")


def test_inspection_replays_the_original_observation_and_binds_call_id_to_page(monkeypatch):
    source = Path(os.environ["AUDIT_TEST_BUNDLE"]) / "01_规则包" / "基础规则B001_3.1.json"
    policy = import_b001_policy(source)
    case = uuid4().hex
    db.create_case(case, date(2029, 7, 12), {}, [
        {"case_id": case, "material_id": "package", "page_index": i, "position": i-1, "role": "package_photos",
         "sha256": "a"*64, "object_key": "mock.png"} for i in (1, 2)])
    run_id = uuid4().hex
    with db.engine().begin() as conn:
        conn.execute(text("INSERT INTO policy_artifacts VALUES (:sha,'3.1',CAST(:body AS jsonb)) ON CONFLICT DO NOTHING"),
                     {"sha": policy.sha256, "body": policy.model_dump_json()})
        conn.execute(text("""INSERT INTO audit_runs
            (id,case_id,workspace,version,policy_sha256,idem_key,state,attempt,lease_until)
            VALUES (:id,:case,'demo','3.1',:sha,:id,'collecting',1,now()+interval '120 seconds')"""),
                     {"id": run_id, "case": case, "sha": policy.sha256})
    run = db.get_run(run_id)
    monkeypatch.setattr(mcp, "scoped_run", lambda ctx: (run, time.time()+60))
    monkeypatch.setattr(mcp.storage, "read_png", lambda material: b"example")
    calls = []
    def read(material, data, eid, timeout):
        calls.append(eid)
        return (ImageRead(observation="型号 A", fields=[]),
                [Fact(kind="label_model", subject_id="page1-label", value="A", state="known", evidence_ids=(eid,))])
    monkeypatch.setenv('AUDIT_VISION_MODE', 'ocr')
    monkeypatch.setattr(mcp, "read_image", read)
    first = mcp.inspect_material("package", 1, "package", "call", None)
    assert mcp.inspect_material("package", 1, "package", "call", None) == first
    with pytest.raises(db.ScopeError, match="tool_call_conflict"):
        mcp.inspect_material("package", 2, "package", "call", None)
    assert calls == [first.evidence_id]
    # Simulate the losing completion of two simultaneous initial inspections.
    losing = Evidence(evidence_id=uuid4().hex, run_id=run_id, material_id="package", page_index=1,
                      observation="different provider reading")
    assert mcp.inspection_output(*db.save_evidence(run, "call", losing, [])) == first
    facts, evidence = db.load_evidence(run, [first.evidence_id])
    assert facts[0].evidence_ids == (first.evidence_id,)
    assert evidence[0].observation == first.observation
