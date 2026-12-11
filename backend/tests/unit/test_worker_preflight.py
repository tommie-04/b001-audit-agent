from datetime import date
from unittest.mock import Mock

import pytest

from app import worker
from app.contracts import AuditInput
from app.rules.registry import B001Policy


@pytest.mark.parametrize(("market", "power", "digest_ok", "code", "label"), [
    ("R", None, True, "rule_not_applicable", "pass"),
    ("Q", None, True, "applicability_unknown", "ambiguous"),
    ("R", None, False, "policy_mismatch", None),
])
def test_worker_settles_scope_before_reading_materials(monkeypatch, market, power, digest_ok, code, label):
    policy = B001Policy(version="3.0", source_sha256="a"*64, tag_threshold_mm=100)
    task = AuditInput(case_id="c", run_id="r", rule_id="B001", rule_version="3.0",
                      policy_sha256=policy.sha256 if digest_ok else "b"*64, review_date=date(2029,1,1),
                      declaration={"market":market, "category":"桌面灯", "power_mode":power},
                      materials=[{"material_id":"box","page_index":1,"role":"package_photos","sha256":"c"*64}])
    run = {"id":"r","state":"collecting","policy_sha256":task.policy_sha256,"version":"3.0"}
    monkeypatch.setattr(worker.db, "claim", lambda _: run)
    monkeypatch.setattr(worker.db, "load_input", lambda _: (task, policy))
    monkeypatch.setattr(worker, "collect", Mock(side_effect=AssertionError("unexpected Pi call")))
    monkeypatch.setattr(worker.db, "load_evidence", Mock(side_effect=AssertionError("unexpected material read")))
    finish = Mock()
    monkeypatch.setattr(worker.db, "finish", finish)
    redis = Mock()
    worker.process(redis, "stream-id", {"run_id":"r"})
    result = finish.call_args.args[1]
    assert (result.reason_code, result.label, result.evidence_ids) == (code, label, ())
    redis.xack.assert_called_once_with(worker.STREAM,worker.GROUP,"stream-id")
