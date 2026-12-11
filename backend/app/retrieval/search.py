import hashlib
import os
import time
import re
import unicodedata
from collections import Counter
from functools import lru_cache

import httpx
from qdrant_client import QdrantClient, models

from app.retrieval import local_model

TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*-?|[\u3400-\u9fff]+")
SCRIPTED_DIM = 128


def tokens(text):
    for token in TOKEN.findall(unicodedata.normalize("NFKC", text).lower()):
        if "\u3400" <= token[0] <= "\u9fff":
            yield from token
            yield from (token[i:i + 2] for i in range(len(token) - 1))
        else:
            yield token


def token_id(token):
    return int.from_bytes(hashlib.blake2s(token.encode(), digest_size=4).digest(), "big")


def model_mode():
    mode = os.getenv("AUDIT_EMBEDDING_MODE") or os.environ.get("AUDIT_MODEL_MODE", "scripted")
    if mode not in ("scripted", "local", "live"):
        raise ValueError("unsupported embedding mode")
    return mode


def model_profile():
    mode = model_mode()
    if mode == "live":
        return "live:" + os.environ["EMBEDDING_MODEL"]
    if mode == "local":
        return f"{local_model.MODEL_ID}@{local_model.REVISION}:int8:cls:query-prefix"
    return "scripted:token-hash:128"


def collection_name():
    return f"audit_clauses_v2_{hashlib.sha256(model_profile().encode()).hexdigest()[:12]}"


@lru_cache
def client():
    return QdrantClient(url=os.environ["AUDIT_QDRANT_URL"], timeout=8, check_compatibility=False)


def embed(texts, *, query=False):
    if model_mode() == "local":
        return local_model.encode(texts, query=query)
    if model_mode() == "scripted":
        vectors = []
        for text in texts:
            vector = [0.0] * SCRIPTED_DIM
            for token, count in Counter(tokens(text)).items():
                index = token_id(token)
                vector[index % SCRIPTED_DIM] += count if index & 128 else -count
            vectors.append(vector)
        return vectors
    body = {"model": os.environ["EMBEDDING_MODEL"], "input": texts}
    result = httpx.post(
        os.environ["EMBEDDING_BASE_URL"].rstrip("/") + "/embeddings", json=body,
        headers={"Authorization": f"Bearer {os.environ['EMBEDDING_API_KEY']}"}, timeout=20,
    )
    result.raise_for_status()
    rows = sorted(result.json()["data"], key=lambda item: item["index"])
    if [row["index"] for row in rows] != list(range(len(texts))):
        raise ValueError("embedding_count_mismatch")
    return [row["embedding"] for row in rows]


def search_rules(policy_sha256, query, limit=4, *, method="hybrid", timing=None):
    return _search("audit", "policy_sha256", policy_sha256, query, limit, method, timing)


def search_knowledge(knowledge_sha256, query, limit=4, *, method="hybrid", timing=None):
    return _search("knowledge", "knowledge_sha256", knowledge_sha256, query, limit, method, timing)


def _search(corpus, scope_key, snapshot, query, limit, method, timing):
    if method not in ("bm25", "dense", "hybrid") or not 1 <= limit <= 20:
        raise ValueError("expected bm25, dense or hybrid and 1–20 hits")
    scope = models.Filter(must=[
        models.FieldCondition(key="corpus", match=models.MatchValue(value=corpus)),
        models.FieldCondition(key=scope_key, match=models.MatchValue(value=snapshot)),
    ])
    branches = []
    if method != "bm25":
        started = time.perf_counter_ns()
        dense = embed([query], query=True)[0]
        if timing is not None:
            timing["embedding_ns"] = time.perf_counter_ns() - started
        branches.append(("dense", dense))
    if method != "dense":
        ids = sorted({token_id(term) for term in tokens(query)})
        if ids:
            branches.append(("bm25", models.SparseVector(indices=ids, values=[1.0] * len(ids))))
    if not branches:
        return []
    if len(branches) == 1:
        name, vector = branches[0]
        params = {"query": vector, "using": name}
    else:
        params = {
            "prefetch": [models.Prefetch(query=v, using=n, filter=scope, limit=20) for n, v in branches],
            "query": models.FusionQuery(fusion=models.Fusion.RRF),
        }
    response = client().query_points(
        collection_name=collection_name(), **params, query_filter=scope, limit=limit, with_payload=True,
    )
    return [point.payload | {"score": point.score} for point in response.points]
