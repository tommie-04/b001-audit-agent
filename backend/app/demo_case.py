import json
from pathlib import Path


def material_path(base: Path, name: str) -> Path:
    path = (base / name).resolve()
    if Path(name).is_absolute() or not path.is_relative_to(base.resolve()):
        raise ValueError("expected a relative material path within inputs")
    return path


SOURCE_ID = "u463143f504a9b3bb8fb5fb712fd216b5"
DECLARATION_FIELDS = ("market", "category", "power_mode", "declared_model", "package_longest_edge_mm")
def read_demo(bundle: Path):
    inputs = bundle / "03_公开开发集" / "inputs"
    with (inputs / "audit_inputs.jsonl").open(encoding="utf-8") as source:
        row = next(item for item in map(json.loads, source) if item["audit_unit_id"] == SOURCE_ID)
    case = {
        "review_date": row["review_date"],
        "declaration": {key: row["metadata"][key] for key in DECLARATION_FIELDS},
        "materials": [{key: material[key] for key in ("material_id", "role", "page_index")} for material in row["materials"]],
    }
    images = [material_path(inputs, material["relative_path"]).read_bytes() for material in row["materials"]]
    return case, images
