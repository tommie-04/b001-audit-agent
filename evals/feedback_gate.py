"""Compare all frozen B001 units and run the organizer's protected-set gate."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from audit import inputs, rows


def compare(pack, baseline, candidate, damaged=False):
    sys.path.insert(0, str(pack / "02_协议与评分/校验工具"))
    from quality import gate, metric
    units = inputs(pack)
    refs = [r for r in rows(pack / "03_公开开发集/references/audit_gold.jsonl") if r["rule_id"] == "B001"]
    # Repair slice was selected by the input condition that exercises the tag path.
    repair = {t["audit_unit_id"] for t in units if t["metadata"].get("package_longest_edge_mm", 100) < 100}

    def select(records, member):
        return [r for r in records if (r["audit_unit_id"] in repair) == member]
    if damaged:
        protected = select(refs, False)[0]["audit_unit_id"]
        candidate = [r if r["audit_unit_id"] != protected else r | dict(
            label="reject" if r["label"] == "pass" else "pass") for r in candidate]
    predictions = {}
    for name, records in (("baseline", baseline), ("candidate", candidate)):
        predictions[name + "_repair"] = select(records, True)
        predictions[name + "_protected"] = select(records, False)
    decision = gate(select(refs, True), select(units, True), select(
        refs, False), select(units, False), predictions)
    # Official quality excludes extraneous rows; a deployment gate must detect them.
    clean = True
    for records in (baseline, candidate):
        check = metric(refs, records, units)
        clean &= all(check[key] == 0 for key in ("invalid", "missing",
                                                 "extraneous", "unidentified_invalid_records"))
    out = {"eligible": bool(clean and decision["promotion_eligible"]), "input_contracts_valid": bool(clean),
           "new_execution_failures": decision["new_execution_failure_ids"], "sets": {}}
    for name, scores in decision["sets"].items():
        out["sets"][name] = {"total": scores["baseline"]["all"], "baseline_correct": scores["baseline"]["correct"],
                             "candidate_correct": scores["candidate"]["correct"], "lost_correct_ids": scores["new_error_ids"]}
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--inject-protected-regression", action="store_true",
                        help="Negative control applied in memory only")
    args = parser.parse_args()
    print(json.dumps({"baseline_sha256": hashlib.sha256(args.baseline.read_bytes()).hexdigest(),
                      "candidate_sha256": hashlib.sha256(args.candidate.read_bytes()).hexdigest(),
                      "negative_control": args.inject_protected_regression,
                      **compare(args.pack, rows(args.baseline), rows(args.candidate), args.inject_protected_regression)}, indent=2))
