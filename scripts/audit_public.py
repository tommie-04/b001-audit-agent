"""Submit public B001 inputs to the running services and export protocol predictions."""
import argparse
import json
import os
import platform
import sys
import time
from collections import Counter
from pathlib import Path
from uuid import uuid4

import httpx

from demo_90mm import await_run, read_events
from app.demo_case import DECLARATION_FIELDS, material_path


def run(args):
    base = args.bundle / "03_公开开发集/inputs"
    args.out.mkdir(parents=True, exist_ok=False)
    inputs = [r for r in map(json.loads, (base / "audit_inputs.jsonl").read_text().splitlines()) if r["rule_id"] == "B001"]
    traces = []
    with httpx.Client(base_url=args.base_url, timeout=35, headers={"Authorization": "Bearer " + os.environ["AUDIT_API_TOKEN"]}) as client:
        profile = client.get("/health").raise_for_status().json()
        with (args.out / "predictions.jsonl").open("w") as result:
            for row in inputs:
                started = time.monotonic()
                case = {"review_date": row["review_date"], "declaration": {k: row["metadata"].get(k) for k in DECLARATION_FIELDS},
                        "materials": [{k: m[k] for k in ("material_id", "role", "page_index")} for m in row["materials"]]}
                files = [("files", ("page.png", material_path(base, m["relative_path"]).read_bytes(), "image/png")) for m in row["materials"]]
                created = client.post("/api/cases", data={"case": json.dumps(case)}, files=files).raise_for_status().json()
                bind = client.post(f"/api/cases/{created['case_id']}/runs", json={"rule_id":"B001", "rule_version":row["rule_version"]},
                                   headers={"Idempotency-Key":uuid4().hex}).raise_for_status().json()
                audit = await_run(client, bind["run_id"])
                latency = round((time.monotonic() - started) * 1000)
                events = read_events(client, bind["run_id"])
                verdict = audit["result"]
                source = {e["evidence_id"]: e for e in audit["evidence"]}
                evidence = []
                for fact in audit["facts"]:
                    for eid in fact["evidence_ids"]:
                        page = source[eid]
                        evidence.append({"material_id": page["material_id"], "page_index": page["page_index"],
                                         "fact": fact.get("observed_text") or page["observation"],
                                         **({"bbox": fact["bbox"]} if fact.get("bbox") else {})})
                prediction = {k: verdict[k] for k in ("label","applicability","execution_status","reason","reason_code")}
                if verdict.get("error_code"):
                    prediction["error_code"] = verdict["error_code"]
                prediction.update(audit_unit_id=row["audit_unit_id"], rule_id="B001", rule_version=row["rule_version"],
                                  artifact_version=bind["policy_sha256"], trace_id=bind["run_id"], evidence=evidence,
                                  cost_units=None, latency_ms=latency)
                result.write(json.dumps(prediction, ensure_ascii=False) + "\n")
                result.flush()
                traces.append({"audit_unit_id": row["audit_unit_id"], "version": row["rule_version"], "state": audit["state"],
                               "run_id": bind["run_id"], "material_sha256s": created["material_sha256s"],
                               "tool_finishes": dict(Counter(e["data"]["tool"] for e in events if e["event"] == "tool_finished")),
                               "tool_failures": sum(e["event"] == "tool_finished" and not e["data"]["ok"] for e in events),
                               "result": verdict["label"], "reason_code": verdict["reason_code"]})
    report = {"profile": profile, "units": len(traces), "host": platform.machine(), "runs": traces}
    (args.out / "traces.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"profile": profile, "states": Counter(t["state"] for t in traces)}))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--bundle", type=Path, required=True)
    cli.add_argument("--base-url", default="http://127.0.0.1:8000")
    cli.add_argument("--out", type=Path, required=True)
    run(cli.parse_args())
