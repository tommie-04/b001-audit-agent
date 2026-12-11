"""Score frozen clause judgments and time uncached hybrid retrieval against Qdrant."""
import argparse
from collections import Counter
import csv
import hashlib
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import platform
import random
import subprocess
import sys
import time

from qdrant_client import models

from app.retrieval.corpus import documents
from app.retrieval.search import client, collection_name, model_mode, model_profile, search_knowledge, search_rules

QUESTIONS = Path(__file__).parent / "retrieval" / "questions.jsonl"
METHODS = ("bm25", "dense", "hybrid")


def read_questions(path, scopes):
    rows = [json.loads(line) for line in path.read_bytes().splitlines()]
    if len({r["id"] for r in rows}) != 40 or len(rows) != 40:
        raise ValueError("expected forty distinct question IDs")
    for row in rows:
        gold = set(row["gold"])
        if not gold or len(gold) != len(row["gold"]) or not gold <= scopes[row["scope"]]["ids"]:
            raise ValueError(f"invalid judgments for {row['id']}")
    return rows


def snapshot_scopes(rule_dir):
    scopes = {}
    for docs in documents(rule_dir):
        first = docs[0]
        knowledge = first["corpus"] == "knowledge"
        key = "knowledge_sha256" if knowledge else "policy_sha256"
        name = "knowledge" if knowledge else first["rule_version"]
        snapshot = first[key]
        # Verify exact eligible IDs and payloads including provenance before scoring.
        match = models.Filter(must=[models.FieldCondition(key=key, match=models.MatchValue(value=snapshot)),
                                    models.FieldCondition(key="corpus", match=models.MatchValue(value=first["corpus"]))])
        points, more = client().scroll(collection_name(), scroll_filter=match, limit=len(docs)+1,
                                       with_payload=True, with_vectors=False)
        expected = {doc["clause_id"]: doc for doc in docs}
        actual = {point.payload["clause_id"]: point.payload for point in points}
        if more or len(points) != len(docs) or actual != expected:
            raise ValueError(f"incomplete or stale index for {name}, re-run app.retrieval.index")
        scopes[name] = {"snapshot": snapshot, "key": key, "ids": set(expected),
                        "version": first["rule_version"], "corpus": first["corpus"]}
    return scopes


def get_hits(row, scopes, method, timing=None):
    scope = scopes[row["scope"]]
    search = search_knowledge if scope["corpus"] == "knowledge" else search_rules
    return search(scope["snapshot"], row["query"], limit=4, method=method, timing=timing)


def score(row, hits, scope):
    ranked = [hit["clause_id"] for hit in hits]
    wrong_version = sum(hit.get("rule_version") != scope["version"] for hit in hits)
    wrong_scope = sum(hit.get("corpus") != scope["corpus"] or hit.get(scope["key"]) != scope["snapshot"]
                      for hit in hits)
    valid = [hit["clause_id"] if hit.get("rule_version") == scope["version"]
             and hit.get("corpus") == scope["corpus"] and hit.get(scope["key"]) == scope["snapshot"]
             else None for hit in hits]
    gold = set(row["gold"])
    ranks = [i for i, key in enumerate(valid, 1) if key in gold]
    return {"ranked": ranked, "recall_at_4": len(set(valid) & gold) / len(gold),
            "mrr_at_4": 1 / ranks[0] if ranks else 0,
            "wrong_version_hits": wrong_version, "wrong_scope_hits": wrong_scope}


def quality(rows, scopes):
    result = []
    for row in rows:
        rankings = {}
        for method in METHODS:
            rankings[method] = score(row, get_hits(row, scopes, method), scopes[row["scope"]])
        result.append({"id": row["id"], "scope": row["scope"], "gold": row["gold"], "methods": rankings})
    aggregates = {}
    for method in METHODS:
        samples = [r["methods"][method] for r in result]
        aggregates[method] = {k: sum(s[k] for s in samples) / len(samples) for k in ("recall_at_4", "mrr_at_4")}
        for k in ("wrong_version_hits", "wrong_scope_hits"):
            aggregates[method][k] = sum(s[k] for s in samples)
    return result, aggregates


def percentiles(samples):
    values = sorted(samples)
    return {f"p{p}_ms": values[math.ceil(p / 100 * len(values)) - 1] / 1e6 if values else None
            for p in (50, 95)}


def latency(rows, scopes, seed):
    for row in rows:
        get_hits(row, scopes, "hybrid")
    rng = random.Random(seed)
    samples = []
    for repeat in range(1, 21):
        sequence = list(rows)
        rng.shuffle(sequence)
        for row in sequence:
            timing = {}
            start = time.perf_counter_ns()
            error = None
            try:
                hits = get_hits(row, scopes, "hybrid", timing)
                if not hits:
                    raise ValueError("empty response")
            except Exception as exc:
                error = type(exc).__name__
            elapsed = time.perf_counter_ns() - start
            samples.append({"round": repeat, "query_id": row["id"], "total_ns": elapsed,
                            "embedding_ns": timing.get("embedding_ns", 0), "error": error})
    ok = [s for s in samples if s["error"] is None]
    return samples, {"attempts": len(samples), "successes": len(ok), "failures": len(samples)-len(ok),
                     "warmup_queries": len(rows), "rounds": 20, "concurrency": 1, "seed": seed,
                     "total": percentiles([s["total_ns"] for s in ok]),
                     "excluding_embedding": percentiles([s["total_ns"]-s["embedding_ns"] for s in ok])}


def host_info():
    cpu = platform.processor()
    if sys.platform == "darwin":
        cpu = subprocess.check_output(["sysctl","-n","machdep.cpu.brand_string"], text=True).strip()
        ram = int(subprocess.check_output(["sysctl","-n","hw.memsize"], text=True))
    else:
        ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") if sys.platform == "linux" else None
    packages = ["qdrant-client", "numpy"] + (["onnxruntime", "tokenizers"] if model_mode() == "local" else [])
    return {"system": platform.platform(), "machine": platform.machine(), "cpu": cpu,
            "logical_cpus": os.cpu_count(), "ram_bytes": ram, "python": platform.python_version(),
            "packages": {name: version(name) for name in packages}, "qdrant": client().info().version}


def run(rule_dir, output, seed):
    scopes = snapshot_scopes(rule_dir)
    rows = read_questions(QUESTIONS, scopes)
    rankings, quality_metrics = quality(rows, scopes)
    samples, timing = latency(rows, scopes, seed)
    report = {
        "git_revision": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "questions_sha256": hashlib.sha256(QUESTIONS.read_bytes()).hexdigest(), "query_count": len(rows),
        "categories": dict(Counter(r["category"] for r in rows)), "multi_gold_count": sum(len(r["gold"])>1 for r in rows),
        "collection": collection_name(), "embedding_mode": model_mode(), "model_profile": model_profile(),
        "scopes": {k: {"sha256": s["snapshot"], "passages": len(s["ids"])} for k,s in scopes.items()},
        "host": host_info(), "quality": quality_metrics, "latency": timing,
    }
    output.mkdir(parents=True, exist_ok=True)
    for name, value in (("report.json", report), ("rankings.json", rankings)):
        (output/name).write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n")
    with (output/"latency.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(samples[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(samples)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if timing["failures"] or any(m["wrong_scope_hits"] or m["wrong_version_hits"]
                                          for m in quality_metrics.values()) else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rule-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20261211)
    args = parser.parse_args()
    raise SystemExit(run(args.rule_dir, args.output, args.seed))
