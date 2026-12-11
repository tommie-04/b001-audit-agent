"""Summarize a public API run and its isolated plugin reports for publication."""
import argparse
from collections import Counter
import hashlib
import json
from math import ceil
from pathlib import Path


def summarize(directory):
    traces = json.loads((directory / "traces.json").read_text())
    plugins = json.loads((directory / "plugins.json").read_text())
    prediction_file = directory / "predictions.jsonl"
    predictions = {row["audit_unit_id"]: row for row in map(json.loads, prediction_file.read_text().splitlines())}
    runs = traces["runs"]
    if len(runs) != len(predictions) or {r["audit_unit_id"] for r in runs} != predictions.keys():
        raise ValueError("prediction and trace units differ")
    for item in plugins.values():
        if item["errors"]:
            raise ValueError("evaluation plugin reported errors")
    latencies = sorted(p["latency_ms"] for p in predictions.values())
    calls = Counter()
    for run in runs:
        calls.update(run["tool_finishes"])
    return {
        "dataset": "public B001, ten paired cases", "service_profile": traces["profile"], "units": len(runs),
        "prediction_sha256": hashlib.sha256(prediction_file.read_bytes()).hexdigest(),
        "metrics": {name: report["metrics"] for name, report in plugins.items()},
        "tool_finishes": dict(calls), "tool_failures": sum(r["tool_failures"] for r in runs),
        "api_wall_ms": {"n": len(latencies), "p50": latencies[ceil(.50*len(latencies))-1],
                        "p95": latencies[ceil(.95*len(latencies))-1],
                        "scope": "case upload through terminal GET, including queue and polling"},
        "per_unit": [{k:v for k,v in r.items() if k != "material_sha256s"} for r in runs],
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    args.out.write_text(json.dumps(summarize(args.directory), ensure_ascii=False, indent=2) + "\n")
