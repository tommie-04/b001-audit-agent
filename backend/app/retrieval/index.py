import argparse
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import models

from app.retrieval.search import client, collection_name, embed, token_id, tokens
from app.rules.registry import import_b001_policy


def documents(rule_dir: Path):
    shared = []
    for name in ("规则总则.md", "规则口径补充说明.md"):
        body = (rule_dir / name).read_bytes()
        text = body.decode("utf-8")
        blocks = re.split(r"(?m)^## ", text)
        for n, block in enumerate(blocks):
            if block.strip():
                shared.append((f"{name}:{n}", block.strip(), hashlib.sha256(body).hexdigest(), name))
    for version in ("3.0", "3.1"):
        path = rule_dir / f"基础规则B001_{version}.json"
        policy = import_b001_policy(path)
        source = json.loads(path.read_text(encoding="utf-8"))
        clauses = re.split(r"(?m)^([1-6])\. ", source["rule_text"])
        docs = [("B001.scope", clauses[0].strip(), policy.source_sha256, path.name)] + [
            (f"B001.{clauses[i]}", clauses[i + 1].strip(), policy.source_sha256, path.name)
            for i in range(1, len(clauses), 2)
        ]
        yield [
            {"clause_id": key, "text": content, "source_sha256": sha, "source": name,
             "rule_version": version, "policy_sha256": policy.sha256}
            for key, content, sha, name in docs + shared
        ]


def sparse_vectors(texts):
    counts = [Counter(tokens(text)) for text in texts]
    population = len(counts)
    frequencies = Counter(term for doc in counts for term in doc)
    mean = sum(map(Counter.total, counts)) / population
    if len({token_id(term) for term in frequencies}) != len(frequencies):
        raise ValueError("sparse_token_hash_collision")

    for doc in counts:
        normalization = 1.2 * (0.25 + 0.75 * doc.total() / mean)
        weights = sorted((
            token_id(term), math.log1p((population - frequencies[term] + 0.5) / (frequencies[term] + 0.5))
            * frequency * 2.2 / (frequency + normalization),
        ) for term, frequency in doc.items())
        yield models.SparseVector(indices=[i for i, _ in weights], values=[v for _, v in weights])


def build_index(rule_dir: Path):
    index = collection_name()
    groups = list(documents(rule_dir))
    db = client()
    for docs in groups:
        contents = [doc["text"] for doc in docs]
        dense = embed(contents)
        if not db.collection_exists(index):
            db.create_collection(
                index, vectors_config={"dense": models.VectorParams(size=len(dense[0]), distance=models.Distance.COSINE)},
                sparse_vectors_config={"bm25": models.SparseVectorParams()},
            )
            db.create_payload_index(index, field_name="policy_sha256", field_schema=models.PayloadSchemaType.KEYWORD)
        points = [
            models.PointStruct(
                id=str(uuid5(NAMESPACE_URL, f"audit/{doc['policy_sha256']}/{doc['clause_id']}/{doc['source_sha256']}")),
                vector={"dense": vector, "bm25": sparse}, payload=doc,
            )
            for doc, vector, sparse in zip(docs, dense, sparse_vectors(contents), strict=True)
        ]
        db.upsert(index, points=points, wait=True)
    return {"collection": index, "indexed": sum(map(len, groups))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rule-dir", required=True, type=Path)
    print(json.dumps(build_index(parser.parse_args().rule_dir), ensure_ascii=False))
