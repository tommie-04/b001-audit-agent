"""Public B001 image inference and separately invoked scoring."""
import argparse
import hashlib
import json
import sys
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.contracts import AuditInput, Declaration, Evidence, Fact
from app.rules.b001 import evaluate_b001
from app.rules.registry import import_b001_policy
from app.tools import ocr


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def inputs(pack):
    return [row for row in rows(pack / "03_公开开发集/inputs/audit_inputs.jsonl") if row["rule_id"] == "B001"]


def assets(pack, row):
    base = (pack / "03_公开开发集/inputs").resolve()
    for material in row["materials"]:
        path = (base / material["relative_path"]).resolve()
        if not path.is_relative_to(base):
            raise ValueError("unexpected asset path")
        data = path.read_bytes()
        yield material, data, hashlib.sha256(data).hexdigest()


def observe(args):
    args.cache.mkdir(parents=True, exist_ok=True)
    for row in inputs(args.pack):
        for _, data, digest in assets(args.pack, row):
            out = args.cache / (digest + ".json")
            if not out.exists():
                scene = ocr.recognize(data, args.timeout)
                out.write_text(json.dumps(scene, ensure_ascii=False))
    print("OCR cache ready", args.cache)


def predict_one(args, row, policy):
    from app.tools.vision import _live
    pages = list(assets(args.pack, row))
    uid = row["audit_unit_id"]
    task = AuditInput(case_id=row["sample_id"], run_id=uid, rule_id="B001", rule_version=policy.version,
                      policy_sha256=policy.sha256, review_date=row["review_date"],
                      declaration={k: v for k, v in row["metadata"].items() if k in Declaration.model_fields},
                      materials=[{k: m[k] for k in ("material_id", "page_index", "role")} | {"sha256": digest} for m, _, digest in pages])
    observations, facts = [], []
    if args.mode == "direct-vlm":
        from app.tools.vision import direct_decision
        return direct_decision(row, pages, args.pack, policy, args.timeout)
    for material, data, digest in pages:
        if args.mode == "vlm-rules":
            reading = _live(data, material["role"], args.timeout)
        else:
            scene = json.loads((args.cache / (digest + ".json")).read_text()
                               ) if args.cache else ocr.recognize(data, args.timeout)
            reading = ocr.extract(scene, material["role"], layout=args.mode != "ocr-text", certify_absence=args.mode in (
                "ocr-completeness", "ocr-rules"), refine=args.mode == "ocr-rules")
        for n, field in enumerate(reading["fields"]):
            eid = f'{material["material_id"]}: {material["page_index"]}: {n}'
            attrs = dict(evidence_id=eid, run_id=uid, material_id=material["material_id"], page_index=material["page_index"],
                         observation=field.get("observed_text") or reading["observation"], bbox=field.get("bbox"))
            observations.append(Evidence(**attrs))
            facts.append(Fact.model_validate(field | {"subject_id": f'{material["material_id"]}: {
                         material["page_index"]}: {field["subject_id"]}', "evidence_ids": [eid]}))
    result = evaluate_b001(task, facts, observations, policy)
    payload = result.model_dump(include={"label", "applicability", "execution_status",
                                         "error_code", "reason", "reason_code"}, exclude_none=True)
    payload["label"] = result.label
    payload["applicability"] = result.applicability
    # Return all visually recognized business facts, including corroborating pages.
    payload["evidence"] = [{"material_id": e.material_id, "page_index": e.page_index, "fact": e.observation,
                            **({"bbox": e.bbox} if e.bbox else {})} for e in observations]
    return payload


def predict(args):
    policies = {v: import_b001_policy(args.pack / f"01_规则包/基础规则B001_{v}.json") for v in ("3.0", "3.1")}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w") as f:
        for row in inputs(args.pack):
            start = time.monotonic()
            v = row["rule_version"]
            try:
                payload = predict_one(args, row, policies[v])
            except Exception as exc:
                payload = dict(label=None, applicability=None, execution_status="error", error_code=type(exc).__name__,
                               reason_code="inference_error", reason=f"{type(exc).__name__}: inference unavailable", evidence=[])
                print(row["audit_unit_id"], type(exc).__name__, file=sys.stderr)
            record = dict(audit_unit_id=row["audit_unit_id"], rule_id="B001", rule_version=v, artifact_version=policies[v].sha256,
                          trace_id=row["audit_unit_id"], cost_units=None, latency_ms=round((time.monotonic() - start) * 1000), **payload)
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


def normalized(s):
    return unicodedata.normalize("NFKC", s).strip()


def score(args):
    sys.path.insert(0, str(args.pack / "02_协议与评分/校验工具"))
    from quality import metric
    from contracts import iou
    units = inputs(args.pack)
    references = [r for r in rows(args.pack / "03_公开开发集/references/audit_gold.jsonl") if r["rule_id"] == "B001"]
    preds = ([r for r in rows(args.pack / "03_公开开发集/reference_predictions.jsonl") if r["rule_id"] == "B001"]
             if args.command == "reference-check" else rows(args.output))
    by_id = {p["audit_unit_id"]: p for p in preds}
    official = metric(references, preds, units)
    counts = dict(readable=0, matched_text=0, matched_text_iou50=0)
    for ref in references:
        evidence = by_id.get(ref["audit_unit_id"], {}).get("evidence", [])
        for page in ref["evidence"]:
            for fact in page.get("visible_facts", []):
                if not fact["readable"]:
                    continue
                counts["readable"] += 1
                matches = [item for item in evidence if (item["material_id"], item["page_index"], normalized(item["fact"])) ==
                           (page["material_id"], page["page_index"], normalized(fact["text"]))]
                counts["matched_text"] += bool(matches)
                counts["matched_text_iou50"] += any(e.get("bbox")
                                                    and iou(e["bbox"], fact["bbox"]) >= .5 for e in matches)
    summary = {k: official[k] for k in ("all", "correct", "accuracy", "quality", "machine_review_rate",
                                        "machine_accuracy", "error", "invalid", "missing", "label_confusion_matrix")}
    summary["readable_fact_recall"] = counts
    summary["version_correct"] = {v: sum(r["audit_unit_id"] in official["correct_ids"]
                                         for r in references if r["rule_version"] == v) for v in ("3.0", "3.1")}
    paired = {}
    correct = set(official["correct_ids"])
    for ref in references:
        paired.setdefault(ref["case_name"], []).append(ref["audit_unit_id"] in correct)
    summary["paired_scenarios"] = {"all": len(
        paired), "correct_on_all_versions": sum(all(v) for v in paired.values())}
    summary["failed"] = [dict(unit=r["audit_unit_id"], sample=r["case_name"], expected=r["label"], actual=official["outcomes"]
                              [r["audit_unit_id"]]) for r in references if r["audit_unit_id"] not in official["correct_ids"]]
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("observe", "predict", "score", "reference-check"))
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--cache", type=Path,
                        help="Apple Vision scenes from observe, indexed by source image hash")
    parser.add_argument("--mode", choices=("ocr-text", "ocr-layout", "ocr-completeness",
                                           "ocr-rules", "direct-vlm", "vlm-rules"), default="ocr-rules")
    parser.add_argument("--output", type=Path, default=Path("runs/b001.jsonl"))
    parser.add_argument("--timeout", type=float, default=45)
    args = parser.parse_args()
    if args.command == "observe" and not args.cache:
        parser.error("observe requires --cache")
    {"observe": observe, "predict": predict, "score": score, "reference-check": score}[args.command](args)
