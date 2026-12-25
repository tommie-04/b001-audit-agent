"""Run from repository root with PYTHONPATH=backend python -m evals.dialogue_eval."""
import argparse
from contextlib import ExitStack
from functools import partial
import json
import os
from pathlib import Path
import re
from statistics import mean
from unittest.mock import patch

from qdrant_client import QdrantClient
from app.retrieval import index, search
from app.support import answers, index as public
from evals.dialogues import DIALOGUES


def identity(row, version):
    return f"{version or row['source']}/{row['section']}"


def predict(questions, variant):
    # Replay exactly the previous question and returned version like PolicyHelp.
    previous = version = None
    rows = []
    method = variant if variant in ("bm25", "dense") else "hybrid"
    for question in questions:
        attempts = []
        raw = []
        generated = []

        def lookup_rules(sha, query):
            hits = search.search_rules(sha, query, method=method)
            raw.extend(f"{h['rule_version']}/{h['clause_id']}" for h in hits)
            attempts.append(query)
            return hits

        def lookup_public(query):
            attempts.append(query)
            hits = public.retrieve(query, method)
            if hits or not raw:
                raw[:] = [identity(h, None) for h in hits]
            return hits

        original = answers.generate

        def generate(*args):
            generated.append(True)
            return original(*args) if variant == "full" else None

        with ExitStack() as stack:
            stack.enter_context(patch.object(answers, "search_rules", lookup_rules))
            stack.enter_context(patch.object(answers, "retrieve", lookup_public))
            stack.enter_context(patch.object(answers, "generate", generate))
            if variant == "no_retry":
                stack.enter_context(patch.object(answers, "public_sources",
                                                 partial(answers.public_sources, retry=False)))
            if variant == "always_context":
                stack.enter_context(patch.object(answers, "public_sources",
                                                 lambda q, prev, query: lookup_public(query)))
            draft = answers.Ask(question=question, auto=True, previous=previous, previous_version=version)
            result = answers.answer(draft, None)
        scope = result.get("version")
        rows.append(dict(scope="clarify" if result["mode"] == "clarify" else scope or "US",
                         mode=result["mode"], text=result["answer"], queries=attempts,
                         raw=raw, model=bool(generated) and variant == "full",
                         sources=[identity(s, scope) for s in result["sources"]]))
        if variant != "no_history":
            previous, version = question, scope
    return rows


def score(turn, row):
    gold = set(turn.sections)
    result = {"route": turn.scope == row["scope"]}
    checks = all(re.search(pattern, row["text"], re.I) for pattern in turn.checks)
    if gold:
        hits = gold.intersection(row["raw"][:4])
        result["hit1"] = bool(gold.intersection(row["raw"][:1]))
        result.update(precision=len(hits)/4, recall=len(hits)/len(gold))
        refs = [int(n) for n in re.findall(r"\[(\d+)\]", row["text"])]
        valid = all(1 <= n <= len(row["sources"]) for n in refs)
        cited = {row["sources"][n-1] for n in refs} if valid else set()
        result["citation"] = gold <= cited
        result["content"] = checks and row["mode"] in ("rule", "generated")
        result["pipeline"] = result["route"] and result["citation"] and result["content"]
        if turn.memory:
            # Strict follow-up success, including the carried slot(s) and citation.
            result["memory"] = result["pipeline"]
            result["context_hit"] = result["route"] and gold <= hits
    else:
        result["boundary"] = result["route"] and checks and not row["sources"] and not row["queries"]
        result["pipeline"] = result["boundary"]
    return result


def summarize(scores, full):
    keys = ["route", "hit1", "precision", "recall", "context_hit", "boundary"]
    if full:
        keys.extend(["citation", "content", "memory", "pipeline"])
    metrics = {}
    for key in keys:
        values = [r[key] for r in scores if key in r]
        if values:
            metrics[key] = dict(n=len(values), mean=round(mean(values), 6))
            if isinstance(values[0], bool):
                metrics[key]["passed"] = sum(values)
    return metrics


def evaluate(variant, trace=None):
    details = {}
    for group, turns in DIALOGUES.items():
        predictions = predict([t.question for t in turns], variant)
        for i, (turn, row) in enumerate(zip(turns, predictions, strict=True), 1):
            key = f"{group}/{i}"
            if trace is not None and variant == "full":
                trace.write(json.dumps(dict(key=key, **row), ensure_ascii=False)+"\n")
                trace.flush()
            metrics = score(turn, row)
            # Do not publish source text or local model replies.
            if variant != "full":
                for k in ("pipeline", "memory", "citation", "content"):
                    metrics.pop(k, None)
            details[key] = dict(raw=row["raw"], attempts=len(row["queries"]), scope=row["scope"], **metrics)
            if variant == "full":
                details[key].update(mode=row["mode"], sources=row["sources"], model=row["model"],
                                    refs=re.findall(r"\[(\d+)\]", row["text"]))
                print(key, row["mode"], metrics["pipeline"], flush=True)
    return aggregate(details, variant == "full")


def aggregate(details, full):
    metrics = summarize(list(details.values()), full)
    if full:
        completed = sum(all(details[f"{group}/{i}"]["pipeline"] for i in range(1, len(turns)+1))
                        for group, turns in DIALOGUES.items())
        metrics["conversation"] = dict(n=len(DIALOGUES), passed=completed,
                                       mean=round(completed/len(DIALOGUES), 6))
    return dict(metrics=metrics, turns=details)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("runs/dialogues.json"))
    parser.add_argument("--trace", type=Path, help="Local diagnostic JSONL for synthetic turns only")
    args = parser.parse_args()
    os.environ.update(AUDIT_EMBEDDING_MODE="local", SUPPORT_LLM="ollama", SUPPORT_FOLLOWUP_RETRY="1")
    os.environ.setdefault("AUDIT_EMBEDDING_DIR", "local-data/bge-small-zh-v1.5")
    with ExitStack() as stack:
        trace = stack.enter_context(args.trace.open("w")) if args.trace else None
        db = QdrantClient(":memory:")
        stack.callback(db.close)
        for module in (search, index, public):
            stack.enter_context(patch.object(module, "client", lambda: db))
        root = Path(os.environ["AUDIT_RULE_DIR"])
        snapshot = index.build_index(root)
        public.build()
        snapshot["policies"] = next(a.collection_name for a in db.get_aliases().aliases if a.alias_name == public.ALIAS)
        snapshot["rules"] = [g[0]["policy_sha256"] for g in answers.documents(root) if "policy_sha256" in g[0]]
        report = dict(snapshot=snapshot, groups=len(DIALOGUES), model="qwen3:4b", variants={})
        for variant in ("bm25", "dense", "no_history", "no_retry", "always_context", "full"):
            result = evaluate(variant, trace)
            print(variant, result["metrics"], flush=True)
            report["variants"][variant] = result
        if not any(r["mode"] == "generated" for r in result["turns"].values()):
            raise RuntimeError("No generated responses. Check Ollama before publishing.")
        args.output.parent.mkdir(exist_ok=True, parents=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n")


if __name__ == "__main__":
    main()
