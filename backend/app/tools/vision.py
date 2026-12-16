import json
import os
from pathlib import Path
from app.tools import ocr
from app.contracts import Contract, Coordinate, Fact, NonEmpty
FIXTURE_PATH = Path(__file__).resolve().parents[3] / "evals/fixtures/90mm-observations.json"


class ImageRead(Contract):
    observation: NonEmpty
    bbox: tuple[Coordinate, Coordinate, Coordinate, Coordinate] | None = None
    fields: list[dict]


def _scripted(material):
    fixtures = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    if material["sha256"] not in fixtures:
        raise ValueError("scripted_fixture_not_found")
    return fixtures[material["sha256"]]


def read_image(material, image, evidence_id, timeout):
    mode = os.getenv("AUDIT_VISION_MODE") or "scripted"
    if mode == "ocr":
        raw = ocr.extract(ocr.recognize(image, timeout), material["role"])
    elif mode == "scripted":
        raw = _scripted(material)
    else:
        raise ValueError("unsupported_vision_mode")
    reading = ImageRead.model_validate(raw)
    facts = [Fact.model_validate(field | {
        "subject_id": f'{material["material_id"]}:{material["page_index"]}:{field["subject_id"].strip()}',
        "evidence_ids": [evidence_id],
    }) for field in reading.fields]
    if not facts:
        raise ValueError("empty_visual_read")
    return reading, facts
