"""Convert Apple Vision text lines and pixel contours to page-local observations."""
import json
import os
import re
import subprocess
import unicodedata

FIELDS = {
    "型号": "label_model", "材料编号": "label_number", "覆盖型号": "covered_models",
    "有效起始日": "valid_from", "有效截止日": "valid_until",
}


def recognize(image: bytes, timeout: float):
    result = subprocess.run([os.environ["AUDIT_OCR_BIN"]], input=image, capture_output=True,
                            check=True, timeout=timeout)
    return json.loads(result.stdout)


def contains(box, line):
    x1, y1, x2, y2 = box
    a, b, c, d = line
    return x1 < (a + c) / 2 < x2 and y1 < (b + d) / 2 < y2


def extract(scene, role, *, layout=True, certify_absence=True, refine=True):
    cert = role == "certificate_pages"
    frames = scene["frames"] if layout else []
    links = {tuple(pair) for pair in scene["links"]} if layout else set()
    subjects = {}
    outer = set()
    lines = scene.get("refinedLines", scene["lines"]) if refine else scene["lines"]
    # Prefer the smallest enclosing contour so one void stamp affects only its own label.

    def container(box):
        ids = [i for i, rect in enumerate(frames) if contains(rect, box)]
        return min(ids, key=lambda i: (frames[i][2] - frames[i][0]) * (frames[i][3] - frames[i][1])) if ids else -1

    for line in lines:
        rect = container(line["bbox"])
        wording = unicodedata.normalize("NFKC", line["text"]).strip()
        if wording == "外包装":
            outer.add(rect)
        if wording == "作废":
            subjects.setdefault(rect, {})["certificate_void" if cert else "label_void"] = (True, line)
            continue
        key, sep, value = wording.partition(":")
        field = FIELDS.get(key.strip())
        if not field or not sep:
            continue
        if cert and field == "label_number":
            field = "certificate_number"
        allowed = ("certificate_number", "covered_models", "valid_from",
                   "valid_until") if cert else ("label_model", "label_number")
        if field not in allowed:
            continue
        value = value.strip()
        if field == "covered_models" and value:
            value = [item.strip() for item in re.split(r"[,、;/；，\n]+", value) if item.strip()]
        subjects.setdefault(rect, {})[field] = (value or None, line)
    fields = []

    def add(kind, sid, value, state, text, bbox):
        fields.append(dict(kind=kind, subject_id=sid, value=value, state=state, observed_text=text, bbox=bbox))
    if not subjects:
        subjects[-1] = {}
    titles = [unicodedata.normalize("NFKC", l["text"]).replace(" ", "") for l in lines]
    correct_role = any(("证明文件" if cert else "包装资料") in title for title in titles)
    if not correct_role and role != "tag_photos":
        subjects = {-1: {}}
    for rect, entries in subjects.items():
        sid = f'{"certificate" if cert else "label"}-{rect}'
        box = frames[rect] if rect >= 0 else None
        for kind, (value, line) in entries.items():
            add(kind, sid, value, "known" if value is not None else "unreadable", line["text"], line["bbox"])
        if not cert:
            attached = bool(outer) or role == "tag_photos"
            located = bool(correct_role and box)
            carrier = "attached_tag" if attached else "outer_package" if located else None
            add("carrier", sid, carrier, "known" if carrier else "unreadable",
                "外包装与独立标签" if attached else "包装标签边框" if located else "载体位置未确认", box)
            if attached:
                connected = any((i, rect) in links or (rect, i) in links for i in outer)
                linked_boxes = [frames[i] for i in outer if (i, rect) in links or (rect, i) in links]
                link_box = None
                if linked_boxes and box:
                    physical = linked_boxes[0]
                    link_box = [min(box[0], physical[0]), min(box[1], physical[1]),
                                max(box[2], physical[2]), max(box[3], physical[3])]
                add("tag_connected", sid, True if connected else None, "known" if connected else "unreadable",
                    "连续线段连接外包装与附签" if connected else "连接关系未确认", link_box or box)
        required = ("certificate_number", "covered_models", "valid_from",
                    "valid_until") if cert else ("label_model", "label_number")
        for kind in required:
            if kind in entries:
                continue
            # A blank OCR result alone does not establish absence. Only the bounded
            # synthetic label with otherwise fully recognized rows is eligible.
            recognized = [line for _, line in entries.values()]
            clear = bool(certify_absence and box and correct_role and recognized and all(
                any(other == line for other in recognized) for line in lines if contains(box, line["bbox"])
                and unicodedata.normalize("NFKC", line["text"]).strip() != "作废"))
            if clear:
                # On these generated labels a single line occupies one row; unused
                # space large enough for another row may contain an unreadable field.
                top = min(line["bbox"][1] for line in recognized)
                bottom = max(line["bbox"][3] for line in recognized)
                row_height = max(line["bbox"][3] - line["bbox"][1] for line in recognized)
                clear = top - box[1] < row_height and box[3] - bottom < 1.7 * row_height
            add(kind, sid, None, "missing" if clear else "unreadable",
                f"完整标签区域未见{kind}" if clear else f"{kind}未能读清", box)
    return {"observation": "；".join(f["observed_text"] for f in fields), "bbox": None, "fields": fields}
