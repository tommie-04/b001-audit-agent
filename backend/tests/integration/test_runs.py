import json
import os
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

pytestmark = pytest.mark.skipif("AUDIT_TEST_BASE_URL" not in os.environ, reason="requires running audit services")


def test_same_materials_are_bound_to_two_distinct_policy_versions():
    headers = {"Authorization": f"Bearer {os.environ['AUDIT_API_TOKEN']}"}
    with httpx.Client(base_url=os.environ["AUDIT_TEST_BASE_URL"], headers=headers) as client:
        with open(os.environ["AUDIT_TEST_BUNDLE"] + "/03_公开开发集/inputs/audit_inputs.jsonl", encoding="utf-8") as data:
            row = next(item for item in map(json.loads, data) if item["audit_unit_id"] == "u463143f504a9b3bb8fb5fb712fd216b5")
            base = Path(data.name).parent
            declaration = {key: row["metadata"][key] for key in ("market", "category", "power_mode", "declared_model", "package_longest_edge_mm")}
            case = {
                "review_date": row["review_date"], "declaration": declaration,
                "materials": [{key: item[key] for key in ("material_id", "role", "page_index")} for item in row["materials"]],
            }
            uploads = [("files", ("material.png", (base / item["relative_path"]).read_bytes(), "image/png")) for item in row["materials"]]
        response = client.post("/api/cases", data={"case": json.dumps(case)}, files=uploads)
        if client.get('/health').json()['vision_mode'] != 'ocr':
            assert response.status_code == 503 and response.json()['detail'] == 'local_ocr_required'
            response = client.post('/api/demo/cases/90mm')
        assert response.status_code == 201, response.text
        key = uuid4().hex
        case_id = response.json()["case_id"]
        path = f"/api/cases/{case_id}/runs"
        request = {"rule_id": "B001", "rule_version": "3.0"}
        first = client.post(path, json=request, headers={"Idempotency-Key": key})
        assert first.status_code == 202, first.text
        assert client.post(path, json=request, headers={"Idempotency-Key": key}).json() == first.json()
        request["rule_version"] = "3.1"
        assert client.post(path, json=request, headers={"Idempotency-Key": key}).status_code == 409
        second = client.post(path, json=request, headers={"Idempotency-Key": uuid4().hex})
        assert second.status_code == 202, second.text
        assert first.json()["run_id"] != second.json()["run_id"]
        assert first.json()["policy_sha256"] != second.json()["policy_sha256"]
        assert first.json()["material_sha256s"] == second.json()["material_sha256s"]
        for _ in range(2):
            detail = client.get(f'/api/cases/{case_id}').raise_for_status().json()
            assert [r['run_id'] for r in detail['runs']] == [first.json()['run_id'], second.json()['run_id']]
            assert [m['sha256'] for m in detail['materials']] == first.json()['material_sha256s']
            assert 'object_key' not in str(detail)
