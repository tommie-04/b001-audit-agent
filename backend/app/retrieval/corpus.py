"""Build searchable passages from the rule pack; never read case labels or answers."""
import hashlib
import json
import re
from pathlib import Path

from app.rules.registry import import_b001_policy

REFERENCES = ("规则总则.md", "规则口径补充说明.md")
ADVANCED = "进阶规则60条.jsonl"


def digest(data: bytes):
    return hashlib.sha256(data).hexdigest()


def knowledge_snapshot(rule_dir: Path):
    sources = [(name, digest((rule_dir / name).read_bytes())) for name in (*REFERENCES, ADVANCED)]
    return digest(json.dumps(sources, separators=(",", ":")).encode())


def passage(key, text, path, sha, **metadata):
    if not text.strip():
        raise ValueError(f"empty passage: {key}")
    return {"clause_id": key, "text": text.strip(), "source_sha256": sha, "source": path.name, **metadata}


def references(rule_dir: Path):
    path = rule_dir / REFERENCES[0]
    body = path.read_bytes()
    for number, section in enumerate(re.split(r"(?m)^## ", body.decode())):
        yield passage(f"General.{number}", section, path, digest(body), rule_id="general")
    path = rule_dir / REFERENCES[1]
    body = path.read_bytes()
    sha = digest(body)
    note = 0
    for line in body.decode().splitlines():
        if line.startswith("|") and not line.startswith(("| 边界 |", "| ---")):
            topic, contents = (part.strip() for part in line.strip().strip("|").split("|"))
            yield passage(f"Supplement.{topic}", f"{topic}：{contents}", path, sha, rule_id="supplement")
        elif line.startswith(("- ", "示例：", "本说明")):
            note += 1
            yield passage(f"Supplement.note{note}", line.removeprefix("- "), path, sha, rule_id="supplement")


def documents(rule_dir: Path):
    shared = list(references(rule_dir))
    for version in ("3.0", "3.1"):
        path = rule_dir / f"基础规则B001_{version}.json"
        policy = import_b001_policy(path)
        content = json.loads(path.read_bytes())
        clauses = re.split(r"(?m)^(\d+)\. ", content["rule_text"])
        if clauses[1::2] != list("123456") or policy.version != version:
            raise ValueError(f"unexpected B001 clauses or version in {path.name}")
        pieces = [("scope", clauses[0]), *zip(clauses[1::2], clauses[2::2], strict=True)]
        docs = [passage(f"B001.{key}", text, path, policy.source_sha256, rule_id="B001")
                for key, text in pieces]
        yield [doc | {"rule_version": version, "corpus": "audit", "policy_sha256": policy.sha256}
               for doc in docs + shared]

    path = rule_dir / ADVANCED
    body = path.read_bytes()
    snapshot = knowledge_snapshot(rule_dir)
    docs = []
    for line in body.splitlines():
        row = json.loads(line)
        if row["version"] != "3.0":
            raise ValueError("unexpected advanced rule version")
        docs.append(passage(row["rule_id"], row["rule_text"], path, digest(body), title=row["title"],
                            rule_id=row["rule_id"], family=row["rule_family"]))
    expected = {f"R{i:03}" for i in range(1, 61)}
    if len(docs) != len(expected) or {doc["rule_id"] for doc in docs} != expected:
        raise ValueError("missing or duplicate advanced rules")
    yield [doc | {"rule_version": "3.0", "corpus": "knowledge", "knowledge_sha256": snapshot}
           for doc in docs + shared]
