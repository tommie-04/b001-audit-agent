from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from compare import compare


def report(*flags):
    return {"plugin_id": "conclusion", "errors": [], "diagnostics": [
        {"audit_unit_id": str(i), "correct": f, "outcome": "pass"} for i, f in enumerate(flags)]}


def test_improvement_cannot_hide_regression():
    assert compare(report(True, False, False), report(False, True, True))["decision"] == "hold"


def test_improved_or_equivalent():
    assert compare(report(True, False), report(True, True))["decision"] == "promote"
    assert compare(report(True), report(True))["decision"] == "retain"


def test_changed_denominator():
    with pytest.raises(ValueError, match="different frozen"):
        compare(report(True), report(True, True))
