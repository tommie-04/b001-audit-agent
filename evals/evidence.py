"""Infer annotation targets from images, or score a saved prediction file."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

from audit import rows
from app.rules.b001 import NUMBER_PATTERN, normalized
from app.tools.ocr import extract, recognize


def annotate(args, directory):
    inputs = directory / "inputs"
    units = {row["audit_unit_id"]: row for row in rows(inputs / "tasks.jsonl")}
    records = []
    for target in rows(inputs / "targets.jsonl"):
        unit = units[target["audit_unit_id"]]
        material = next(m for m in unit["materials"] if (m["material_id"], m["page_index"]) ==
                        (target["material_id"], target["page_index"]))
        path = (inputs / material["relative_path"]).resolve()
        if not path.is_relative_to(inputs.resolve()):
            raise ValueError("invalid asset path")
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        scene = json.loads((args.cache / (digest + ".json")).read_text()
                           ) if args.cache else recognize(data, args.timeout)
        if "材料编号完整文本行" in target["target"]:
            kind = "label_number"
        elif "型号完整文本行" in target["target"]:
            kind = "label_model"
        else:
            raise ValueError("unsupported annotation target")
        fields = [f for f in extract(scene, material["role"])["fields"] if f["kind"] == kind]
        if len(fields) != 1:
            raise ValueError("target does not identify a single visible field")
        field = fields[0]
        value = field["observed_text"] if field["state"] == "known" else None
        status = "value" if value else "unreadable"
        if value and kind == "label_number" and not NUMBER_PATTERN.fullmatch(normalized(field["value"])):
            status = "invalid_value"
        label = {"value": "pass", "unreadable": "ambiguous", "invalid_value": "reject"}[status]
        records.append({k: target[k] for k in ("annotation_id", "audit_unit_id", "material_id", "page_index")} |
                       dict(value=value, status=status, label=label, bbox=field["bbox"]))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))


def score(args, directory):
    sys.path.insert(0, str(args.pack / "02_协议与评分/校验工具"))
    from quality import score_annotations
    refs = rows(directory / "references/annotation_gold.jsonl")
    points, details = score_annotations(refs, rows(args.output), rows(directory / "inputs/tasks.jsonl"))
    print(json.dumps({"correct": sum(d["correct"] for d in details), "all": len(
        refs), "points_of_7": points, "details": details}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("predict", "score"))
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--output", type=Path, default=Path("runs/annotations.jsonl"))
    parser.add_argument("--timeout", type=float, default=45)
    args = parser.parse_args()
    directory = args.pack / "03_公开开发集/标注样例"
    (annotate if args.command == "predict" else score)(args, directory)
