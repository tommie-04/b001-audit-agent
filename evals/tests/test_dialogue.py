import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from evals.dialogues import DIALOGUES
from evals.dialogue_eval import score, summarize


def test_partial_recall_and_missing_citation():
    t = DIALOGUES["joint"][0]
    row = dict(raw=[t.sections[0]]*4, sources=t.sections, text="型号 编号 截止 [1]",
               mode="generated", scope=t.scope)
    metrics = score(t, row)
    assert metrics["precision"] == .25 and metrics["recall"] == .5
    assert not metrics["pipeline"]
    assert score(t, dict(row, text=row["text"]+"[2]"))["pipeline"]
    assert not score(t, dict(row, text=row["text"]+"[2][3]"))["pipeline"]
    assert not score(t, dict(row, text=row["text"]+"[2]", mode="references"))["pipeline"]


def test_denominators_and_boundary():
    t = DIALOGUES["limits"][0]
    row = dict(scope="clarify", text="仅支持政策", sources=[], queries=[])
    scores = [score(t, row), score(t, dict(row, queries=["天气"]))]
    metrics = summarize(scores, True)
    assert metrics["boundary"] == dict(n=2, mean=.5, passed=1)
    assert "precision" not in metrics and "memory" not in metrics


def test_wrong_dimension_fails_followup():
    t = DIALOGUES["version-up"][1]
    row = dict(raw=t.sections, sources=t.sections, mode="rule", scope="3.1",
               text="100 mm 不能使用附签 80 mm [1]")
    assert not score(t, row)["memory"]
    assert score(t, dict(row, text="90 mm 不能使用附签 80 mm [1]"))["memory"]


def test_snapshot_consistency():
    from evals.dialogue_eval import aggregate
    snapshot = json.loads((ROOT / "evals/results/dialogues.json").read_text())
    expected = {f"{name}/{i}": t for name, group in DIALOGUES.items()
                for i, t in enumerate(group, 1)}
    assert snapshot["groups"] == len(DIALOGUES)
    for name, variant in snapshot["variants"].items():
        rows = variant["turns"]
        assert set(rows) == set(expected)
        assert aggregate(rows, name == "full")["metrics"] == variant["metrics"]
        for key, row in rows.items():
            t = expected[key]
            assert row["route"] == (row["scope"] == t.scope)
            assert row["attempts"] <= (1 if name in {"no_retry", "always_context"} else 2)
            if t.sections:
                count = len(set(t.sections).intersection(row["raw"][:4]))
                assert row["precision"] == count/4
                assert row["recall"] == count/len(t.sections)
                if name == "full":
                    assert row["pipeline"] == (row["route"] and row["citation"] and row["content"])
            elif name == "full":
                assert row["boundary"] == row["pipeline"]


def test_history_only_follows_returned_scope(monkeypatch):
    from evals import dialogue_eval
    calls = []

    def respond(draft, run):
        calls.append((draft.question, draft.previous, draft.previous_version))
        return dict(mode="rule", answer="test", sources=[], version="3.1")

    monkeypatch.setattr(dialogue_eval.answers, "answer", respond)
    dialogue_eval.predict(["首轮", "追问"], "full")
    dialogue_eval.predict(["新会话"], "full")
    dialogue_eval.predict(["首轮", "追问"], "no_history")
    assert calls[1] == ("追问", "首轮", "3.1")
    assert calls[2] == ("新会话", None, None)
    assert calls[4] == ("追问", None, None)
