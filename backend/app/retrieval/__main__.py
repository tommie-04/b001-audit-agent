"""Search a versioned rule-pack snapshot without creating an audit run."""
import argparse
import json
from pathlib import Path

from app.retrieval.corpus import knowledge_snapshot
from app.retrieval.search import search_knowledge, search_rules
from app.rules.registry import import_b001_policy


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rule-dir", type=Path, required=True)
    parser.add_argument("--scope", choices=("3.0", "3.1", "knowledge"), required=True)
    parser.add_argument("query")
    args = parser.parse_args()
    if args.scope == "knowledge":
        hits = search_knowledge(knowledge_snapshot(args.rule_dir), args.query)
    else:
        policy = import_b001_policy(args.rule_dir / f"基础规则B001_{args.scope}.json")
        hits = search_rules(policy.sha256, args.query)
    print(json.dumps(hits, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
