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
