import hashlib
import os
import re
import unicodedata
from collections import Counter
from functools import lru_cache

import httpx
from qdrant_client import QdrantClient, models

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
    mode = os.environ.get("AUDIT_MODEL_MODE", "scripted")
    if mode not in ("scripted", "live"):
        raise ValueError("unsupported model mode")
    return mode


def collection_name():
    profile = "scripted" if model_mode() == "scripted" else os.environ["EMBEDDING_MODEL"]
    return f"audit_clauses_v2_{hashlib.sha256(profile.encode()).hexdigest()[:12]}"


@lru_cache
def client():
    return QdrantClient(url=os.environ["AUDIT_QDRANT_URL"], timeout=8, check_compatibility=False)


def embed(texts):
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


def search_rules(policy_sha256, query, limit=4):
    return _search("audit", "policy_sha256", policy_sha256, query, limit)


def search_knowledge(knowledge_sha256, query, limit=4):
    return _search("knowledge", "knowledge_sha256", knowledge_sha256, query, limit)


def _search(corpus, scope_key, snapshot, query, limit):
    scope = models.Filter(must=[
        models.FieldCondition(key="corpus", match=models.MatchValue(value=corpus)),
        models.FieldCondition(key=scope_key, match=models.MatchValue(value=snapshot)),
    ])
    index = collection_name()
    dense = models.Prefetch(query=embed([query])[0], using="dense", filter=scope, limit=20)
    ids = sorted({token_id(term) for term in tokens(query)})
    prefetch = [dense]
    if ids:
        prefetch.append(models.Prefetch(
            query=models.SparseVector(indices=ids, values=[1.0] * len(ids)), using="bm25", filter=scope, limit=20,
        ))
    response = client().query_points(
        collection_name=index, prefetch=prefetch, query=models.FusionQuery(fusion=models.Fusion.RRF),
        query_filter=scope, limit=limit, with_payload=True,
    )
    return [point.payload | {"score": point.score} for point in response.points]
