"""Run each named plugin in the public protocol subprocess runner."""
import argparse
import json
import os
from pathlib import Path
import sys

ENTRIES = {"conclusion": "audit_plugins.conclusion:evaluate", "evidence": "audit_plugins.evidence:evaluate"}


def read_rows(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream if line.strip()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle", "inputs", "outputs", "references", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--plugin", choices=[*ENTRIES, "all"], default="all")
    parser.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args()
    examples = args.bundle / "04_最小对接样例"
    protocol = args.bundle / "02_协议与评分/校验工具"
    # The sample runner's directory contains a plugins.py. Use distinct module names.
    os.environ["PYTHONPATH"] = os.pathsep.join([str(Path(__file__).resolve().parent), str(protocol.resolve())])
    sys.path.insert(0, str(examples.resolve()))
    from plugin_runner import run_plugin
    tasks = [r for r in read_rows(args.inputs) if r["rule_id"] == "B001"]
    refs = [r for r in read_rows(args.references) if r["rule_id"] == "B001"]
    outputs = read_rows(args.outputs)
    reports = {}
    for name in ENTRIES if args.plugin == "all" else [args.plugin]:
        item = run_plugin(ENTRIES[name], tasks, outputs, refs, {"schema_version": "1.3.1", "purpose": "public-b001"}, args.timeout)
        reports[name] = {"plugin_id": name, "plugin_version": "1.0.0", "input_schema_version": "1.3.1", **item}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(reports if args.plugin == "all" else reports[args.plugin], ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({name: item["metrics"] for name, item in reports.items()}, ensure_ascii=False))
    return int(any(item["errors"] for item in reports.values()))


if __name__ == "__main__":
    raise SystemExit(main())
