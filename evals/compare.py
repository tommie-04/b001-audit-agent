"""Compare conclusion-plugin reports from the same frozen development units."""
import argparse
import json
from pathlib import Path


def compare(baseline, candidate):
    def outcomes(report):
        if report["plugin_id"] != "conclusion" or report["errors"]:
            raise ValueError("valid conclusion reports required")
        items = report["diagnostics"]
        result = {item["audit_unit_id"]: item for item in items}
        if not result or len(result) != len(items):
            raise ValueError("empty or duplicate unit IDs")
        return result
    before, after = outcomes(baseline), outcomes(candidate)
    if before.keys() != after.keys():
        raise ValueError("different frozen units")
    lost = sorted(uid for uid in before if before[uid]["correct"] and not after[uid]["correct"])
    gained = sorted(uid for uid in before if after[uid]["correct"] and not before[uid]["correct"])
    incomplete = sorted(uid for uid in after if after[uid]["outcome"] in {"error", "invalid", "missing"})
    return {"units": len(after), "lost": lost, "gained": gained, "incomplete": incomplete,
            "decision": "hold" if lost or incomplete else ("promote" if gained else "retain")}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("baseline", type=Path)
    cli.add_argument("candidate", type=Path)
    args = cli.parse_args()
    def read(path):
        result = json.loads(path.read_text())
        return result.get("conclusion", result)
    print(json.dumps(compare(read(args.baseline), read(args.candidate)), ensure_ascii=False, indent=2))
