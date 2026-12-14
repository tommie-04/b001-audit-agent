from datetime import date
from unittest.mock import Mock

import pytest

from app import worker
from app.contracts import AuditInput
from app.rules.registry import B001Policy


@pytest.fixture(autouse=True)
def trace_log(monkeypatch):
    log = Mock()
    monkeypatch.setattr(worker.db, "append_event", log)
    return log


@pytest.mark.parametrize(("market", "power", "digest_ok", "code", "label"), [
    ("R", None, True, "rule_not_applicable", "pass"),
    ("Q", None, True, "applicability_unknown", "ambiguous"),
    ("R", None, False, "policy_mismatch", None),
])
def test_worker_settles_scope_before_reading_materials(monkeypatch, trace_log, market, power, digest_ok, code, label):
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
    assert [c.args[1] for c in trace_log.call_args_list] == ["preflight_finished", "rule_decided"]
    redis.xack.assert_called_once_with(worker.STREAM,worker.GROUP,"stream-id")


@pytest.mark.parametrize("state", ["collecting", "evidence_ready"])
def test_incomplete_page_coverage_is_an_execution_failure(monkeypatch, state):
    from app.contracts import Evidence

    policy = B001Policy(version="3.0", source_sha256="a"*64, tag_threshold_mm=100)
    task = AuditInput(case_id="c", run_id="r", rule_id="B001", rule_version="3.0",
                      policy_sha256=policy.sha256, review_date=date(2029,1,1),
                      declaration={"market":"Q", "category":"桌面灯", "power_mode":"可充电"},
                      materials=[{"material_id":"box","page_index":i,"role":"package_photos","sha256":"c"*64}
                                 for i in (1, 2)])
    run = {"id":"r","state":state,"policy_sha256":policy.sha256,"version":"3.0","evidence_ids":["e1"]}
    monkeypatch.setattr(worker.db, "claim", lambda _: run)
    monkeypatch.setattr(worker.db, "load_input", lambda _: (task, policy))
    monkeypatch.setattr(worker, "collect", lambda *_: ["e1"])
    observed = Evidence(evidence_id="e1", run_id="r", material_id="box", page_index=1, observation="包装")
    monkeypatch.setattr(worker.db, "load_evidence", lambda *_: ([], [observed]))
    monkeypatch.setattr(worker.db, "checkpoint", Mock(side_effect=AssertionError("incomplete checkpoint")))
    finish = Mock()
    monkeypatch.setattr(worker.db, "finish", finish)
    worker.process(Mock(), "stream-id", {"run_id":"r"})
    result = finish.call_args.args[1]
    assert (result.execution_status, result.label, result.error_code) == ("error", None, "collection_incomplete")
