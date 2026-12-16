import os

import numpy as np
import pytest

from app.retrieval import local_model, search


def test_profiles_are_separate(monkeypatch):
    collections = set()
    for mode in ("scripted", "local"):
        monkeypatch.setenv("AUDIT_EMBEDDING_MODE", mode)
        monkeypatch.setenv("EMBEDDING_MODEL", "test-model")
        collections.add(search.collection_name())
    assert len(collections) == 2
    monkeypatch.setenv("AUDIT_EMBEDDING_MODE", "live")
    with pytest.raises(ValueError):
        search.collection_name()


@pytest.mark.skipif(not os.getenv("AUDIT_EMBEDDING_DIR"), reason="requires pinned local ONNX weights")
def test_local_bge_semantics():
    docs = local_model.encode(["奶茶店销售咖啡、茶水和果汁。", "证明文件过期，不能证实资格。"])
    query = local_model.encode(["证书有效期已经截止"], query=True)[0]
    assert np.allclose(np.linalg.norm(docs, axis=1), 1)
    assert np.dot(docs[1], query) > np.dot(docs[0], query)
