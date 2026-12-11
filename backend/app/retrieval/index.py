import argparse
import json
import math
from collections import Counter
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import models

from app.retrieval.search import client, collection_name, embed, token_id, tokens
from app.retrieval.corpus import documents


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
        contents = [f"{doc['clause_id']} {doc['title']} {doc['text']}" if "title" in doc else doc["text"]
                    for doc in docs]
        dense = embed(contents)
        if not db.collection_exists(index):
            db.create_collection(
                index, vectors_config={"dense": models.VectorParams(size=len(dense[0]), distance=models.Distance.COSINE)},
                sparse_vectors_config={"bm25": models.SparseVectorParams()},
            )
            for field in ("policy_sha256", "knowledge_sha256", "corpus"):
                db.create_payload_index(index, field_name=field, field_schema=models.PayloadSchemaType.KEYWORD)
        snapshot = docs[0].get("policy_sha256") or docs[0]["knowledge_sha256"]
        points = [
            models.PointStruct(
                id=str(uuid5(NAMESPACE_URL, f"audit/{snapshot}/{doc['clause_id']}/{doc['source_sha256']}")),
                vector={"dense": vector, "bm25": sparse}, payload=doc,
            )
            for doc, vector, sparse in zip(docs, dense, sparse_vectors(contents), strict=True)
        ]
        db.upsert(index, points=points, wait=True)
    return {"collection": index, "indexed": sum(map(len, groups)),
            "knowledge_sha256": groups[-1][0]["knowledge_sha256"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rule-dir", required=True, type=Path)
    print(json.dumps(build_index(parser.parse_args().rule_dir), ensure_ascii=False))
