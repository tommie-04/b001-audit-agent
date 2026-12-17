import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_report import tool_steps


def test_retries_are_separate_but_replayed_events_count_once():
    event = dict(tool="inspect_material", attempt=1, tool_index=1, call_id="one")
    start = dict(event, event_type="tool_started")
    end = dict(event, event_type="tool_finished", ok=True, elapsed_ms=24)
    steps = tool_steps([start, start, end, end, dict(start, attempt=2),
                        dict(end, attempt=2, error_code="tool_timeout"), dict(start, attempt=3)])
    assert [s["ok"] for s in steps] == [True, False, False]
    assert steps[0]["elapsed_ms"] == 24
    assert steps[-1]["error"] == "collection_incomplete"
    assert tool_steps([end]) == []
    assert tool_steps([]) == []


def test_joint_score_counts_scope_errors_and_execution_failures():
    from local_report import evaluate
    gold = dict(case_name="预检", label="pass", applicability="not_applicable", evidence=[])
    result = dict(execution_status="completed", label="pass", applicability="not_applicable",
                  reason_code="scope", reason="规则不适用")
    row = dict(result=result, version="3.1", events=[], evidence=[], facts=[])
    assert evaluate(row, gold)["correct"]
    assert evaluate(row, gold)["tools"] == 0
    result["applicability"] = "applicable"
    assert not evaluate(row, gold)["correct"]
    result.update(applicability="not_applicable", execution_status="error")
    assert not evaluate(row, gold)["correct"]


def test_same_text_on_another_page_cannot_earn_location_credit():
    from local_report import evaluate
    box = [0.1, 0.1, 0.3, 0.2]
    gold = dict(case_name="标签", label="pass", applicability="applicable",
                evidence=[dict(material_id="box", page_index=1,
                               visible_facts=[dict(readable=True, text="A", bbox=box)])])
    row = dict(result=dict(execution_status="completed", label="pass", applicability="applicable",
                           reason_code="ok", reason="通过"), version="3.1", events=[],
               evidence=[dict(material_id="box", page_index=2, evidence_id="ev")],
               facts=[dict(evidence_ids=["ev"], kind="label_model", state="known",
                           observed_text="Ａ", bbox=box, confidence=.99)])
    assert evaluate(row, gold)["localized"] == 0
    row["evidence"][0]["page_index"] = 1
    assert evaluate(row, gold)["localized"] == 1
