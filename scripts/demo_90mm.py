import argparse
import hashlib
import json
import os
import time
from pathlib import Path
from uuid import uuid4

import httpx

SOURCE_ID = "u463143f504a9b3bb8fb5fb712fd216b5"
DECLARATION_FIELDS = ("market", "category", "power_mode", "declared_model", "package_longest_edge_mm")
EXPECTED = {"3.0": ("pass", "all_checks_satisfied", "100"), "3.1": ("reject", "carrier_not_allowed", "80")}


def read_demo(bundle: Path):
    inputs = bundle / "03_公开开发集" / "inputs"
    with (inputs / "audit_inputs.jsonl").open(encoding="utf-8") as source:
        row = next(item for item in map(json.loads, source) if item["audit_unit_id"] == SOURCE_ID)
    case = {
        "review_date": row["review_date"],
        "declaration": {key: row["metadata"][key] for key in DECLARATION_FIELDS},
        "materials": [{key: material[key] for key in ("material_id", "role", "page_index")} for material in row["materials"]],
    }
    images = [(inputs / material["relative_path"]).read_bytes() for material in row["materials"]]
    return case, images


def await_run(client, run_id):
    deadline = time.monotonic() + 175
    while time.monotonic() < deadline:
        status = client.get(f"/api/runs/{run_id}").raise_for_status().json()
        if status["state"] in ("completed", "error"):
            return status
        time.sleep(0.25)
    raise RuntimeError(f"run did not finish: {run_id}")


def read_events(client, run_id):
    content = client.get(f"/api/runs/{run_id}/events").raise_for_status().text
    events = []
    for block in content.strip().split("\n\n"):
        event = {}
        for line in block.splitlines():
            key, value = line.split(": ", 1)
            event[key] = json.loads(value) if key == "data" else value
        if event:
            events.append(event)
    return events


def verify(summary, case):
    package = next(material for material in case["materials"] if material["role"] == "package_photos")
    evidence_sources = {(item["material_id"], item["page_index"]) for item in case["materials"]}
    assert set(summary["runs"]) == set(EXPECTED)
    assert len({run["run_id"] for run in summary["runs"].values()}) == 2
    assert len({run["result"]["policy_sha256"] for run in summary["runs"].values()}) == 2
    for version, status in summary["runs"].items():
        result = status["result"]
        label, reason, threshold = EXPECTED[version]
        assert status["case_id"] == summary["case_id"]
        assert (result["rule_version"], result["label"], result["applicability"], result["execution_status"]) == (
            version, label, "applicable", "completed",
        ), result
        assert result["reason_code"] == reason and f"{threshold} mm" in result["reason"]
        assert "B001.2" in result["clause_ids"]
        used = [item for item in status["evidence"] if item["evidence_id"] in result["evidence_ids"]]
        assert used and any(item["material_id"] == package["material_id"] for item in used)
        assert all((item["material_id"], item["page_index"]) in evidence_sources for item in used)
        if version == "3.1":
            assert all(item["material_id"] == package["material_id"] for item in used)
        events = summary["events"][version]
        calls = [entry["data"] for entry in events if entry["event"] == "tool_finished" and entry["data"]["ok"]]
        refs = [ref for entry in calls for ref in entry.get("clause_refs", [])]
        assert {"search_rules", "list_materials", "inspect_material"} <= {call["tool"] for call in calls}
        assert refs and any(ref["clause_id"] == "B001.2" for ref in refs)
        assert all(ref["rule_version"] == version for ref in refs)


def main():
    parser = argparse.ArgumentParser(description="Run both B001 versions against the same 90 mm case")
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--mode", choices=("scripted", "live"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    case, images = read_demo(args.bundle)
    hashes = [hashlib.sha256(image).hexdigest() for image in images]
    assert case["declaration"]["package_longest_edge_mm"] == 90
    args.out.mkdir(parents=True, exist_ok=False)
    summary = {"mode": args.mode, "runs": {}, "events": {}, "material_sha256s": hashes}
    try:
        with httpx.Client(base_url=args.base_url, timeout=12, headers={"Authorization": f"Bearer {os.environ['AUDIT_API_TOKEN']}"}) as client:
            assert client.get("/health").raise_for_status().json()["model_mode"] == args.mode
            upload = client.post("/api/cases", data={"case": json.dumps(case, ensure_ascii=False)},
                                 files=[("files", ("material.png", image, "image/png")) for image in images])
            created = upload.raise_for_status().json()
            assert created["material_sha256s"] == hashes
            summary["case_id"] = created["case_id"]
            run_ids = {}
            for version in EXPECTED:
                launch = client.post(f"/api/cases/{created['case_id']}/runs",
                                     json={"rule_id": "B001", "rule_version": version},
                                     headers={"Idempotency-Key": uuid4().hex}).raise_for_status().json()
                assert launch["material_sha256s"] == hashes
                run_ids[version] = launch["run_id"]
            for version, run_id in run_ids.items():
                summary["runs"][version] = await_run(client, run_id)
                summary["events"][version] = read_events(client, run_id)
        verify(summary, case)
        summary["passed"] = True
        print(json.dumps({v: item["result"]["label"] for v, item in summary["runs"].items()}, ensure_ascii=False))
    finally:
        (args.out / "comparison.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
