from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

spec = spec_from_file_location("retrieval_eval", Path(__file__).resolve().parents[3] / "evals/retrieval.py")
retrieval_eval = module_from_spec(spec)
spec.loader.exec_module(retrieval_eval)


def test_multiple_gold_and_wrong_version_does_not_count():
    scope = {"version": "3.0", "corpus": "audit", "key": "policy_sha256", "snapshot": "s0"}
    def hit(key, version):
        return {"clause_id": key, "rule_version": version, "corpus": "audit", "policy_sha256": "s0"}
    hits = [hit("B001.1", "3.1"), hit("B001.2", "3.0")]
    result = retrieval_eval.score({"gold": ["B001.1","B001.2"]}, hits, scope)
    assert result["recall_at_4"] == 0.5
    assert result["mrr_at_4"] == 0.5
    assert result["wrong_version_hits"] == 1


def test_nearest_rank_percentiles():
    assert retrieval_eval.percentiles([i*1_000_000 for i in range(1,101)]) == {"p50_ms":50,"p95_ms":95}
