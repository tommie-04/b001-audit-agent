from pathlib import Path
import json

import pytest
from qdrant_client import QdrantClient

from app.retrieval import index, search
from app.retrieval.corpus import ADVANCED, REFERENCES, documents, knowledge_snapshot


@pytest.fixture
def small_pack(tmp_path: Path):
    (tmp_path / REFERENCES[0]).write_text("# 总则\n## 1. 型号\n文本比较。")
    (tmp_path / REFERENCES[1]).write_text("| 未提交 | 核对缺件 |")
    rows = [{"rule_id": f"R{i:03}", "version": "3.0", "title": f"练习规则{i}",
             "rule_family": "练习", "rule_text": f"材料字段{i}。"} for i in range(1, 61)]
    (tmp_path / ADVANCED).write_text("\n".join(json.dumps(row) for row in rows))
    for version, cutoff in [("3.0", 100), ("3.1", 80)]:
        clauses = (f"规则范围\n1. 型号核对\n2. 包装最长边不小于 {cutoff} 毫米。包装最长边小于 {cutoff} 毫米。"
                   "\n3. 证据\n4. 日期\n5. 冲突\n6. 结论")
        (tmp_path / f"基础规则B001_{version}.json").write_text(json.dumps(
            {"version": version, "rule_id": "B001", "rule_text": clauses}))
    return tmp_path


def test_namespaces_and_idempotent_ingest(small_pack, monkeypatch):
    db = QdrantClient(":memory:")
    monkeypatch.setenv("AUDIT_MODEL_MODE", "scripted")
    monkeypatch.setenv("AUDIT_EMBEDDING_MODE", "scripted")
    monkeypatch.setattr(search, "client", lambda: db)
    monkeypatch.setattr(index, "client", lambda: db)
    first = index.build_index(small_pack)
    assert index.build_index(small_pack) == first
    assert db.count(first["collection"]).count == first["indexed"]
    groups = list(documents(small_pack))
    for group in groups[:2]:
        hits = search.search_rules(group[0]["policy_sha256"], "包装最长边", 4)
        assert any(hit["clause_id"] == "B001.2" for hit in hits)
        assert all(hit["rule_version"] == group[0]["rule_version"] and hit["corpus"] == "audit" for hit in hits)
    hits = search.search_knowledge(first["knowledge_sha256"], "R031", 4)
    assert any(hit["clause_id"] == "R031" for hit in hits)
    assert all(hit["corpus"] == "knowledge" for hit in hits)
    assert search.search_rules(first["knowledge_sha256"], "R031") == []


def test_knowledge_snapshot_tracks_sources(small_pack):
    original = knowledge_snapshot(small_pack)
    with (small_pack / REFERENCES[1]).open("a") as handle:
        handle.write("\n| 新条款 | 测试 |")
    assert original != knowledge_snapshot(small_pack)
    with (small_pack / ADVANCED).open("a") as handle:
        handle.write("\n" + (small_pack / ADVANCED).read_text().splitlines()[0])
    with pytest.raises(ValueError, match="duplicate"):
        list(documents(small_pack))
