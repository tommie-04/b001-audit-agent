import os
from pathlib import Path

import pytest

from app.retrieval.search import search_rules
from app.rules.registry import import_b001_policy

pytestmark = pytest.mark.skipif("AUDIT_TEST_BUNDLE" not in os.environ, reason="requires populated Qdrant")


@pytest.mark.parametrize(("version", "threshold"), [("3.0", "100"), ("3.1", "80")])
def test_hybrid_retrieval_stays_in_frozen_version(version, threshold):
    source = Path(os.environ["AUDIT_TEST_BUNDLE"]) / "01_规则包" / f"基础规则B001_{version}.json"
    policy = import_b001_policy(source)
    results = search_rules(policy.sha256, f"包装最长边 {threshold} 毫米 固定在包装上 附签", 4)
    assert results
    assert {entry["rule_version"] for entry in results} == {version}
    carrier = next(entry for entry in results if entry["clause_id"] == "B001.2")
    assert f"{threshold} 毫米" in carrier["text"]
