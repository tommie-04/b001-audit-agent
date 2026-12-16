"""PaddleOCR text regions → conservative, page-local business facts."""
import re
import unicodedata

from io import BytesIO

import httpx
from PIL import Image

URL = "http://127.0.0.1:58080"
MODEL = "PP-OCRv5_mobile"
MIN_CONFIDENCE = 0.90
PROFILE = f"{MODEL}:paddleocr-3.3.2:layout-v1:{MIN_CONFIDENCE}"
LABEL = {"型号": "label_model", "产品型号": "label_model", "商品型号": "label_model",
         "材料编号": "label_number"}
CERT = {"材料编号": "certificate_number", "覆盖型号": "covered_models",
        "有效起始日": "valid_from", "有效截止日": "valid_until"}


def available():
    try:
        response = httpx.get(URL + "/health", timeout=3, trust_env=False)
        return response.raise_for_status().json()["model"] == MODEL
    except (httpx.HTTPError, ValueError, KeyError):
        return False


def recognize(image: bytes, timeout: float):
    # Preserve normalized coordinates and bound CPU work on high-DPI scans.
    with Image.open(BytesIO(image), formats=["PNG"]) as source:
        if max(source.size) > 1440:
            source.thumbnail((1440,1440), Image.Resampling.LANCZOS)
            buf = BytesIO()
            source.save(buf, "PNG")
            image = buf.getvalue()
    scene = httpx.post(URL + "/recognize", content=image, headers={"Content-Type": "image/png"},
                       trust_env=False, timeout=timeout).raise_for_status().json()
    if scene.get("model") != MODEL or not isinstance(scene.get("lines"), list):
        raise ValueError("vision_profile_changed")
    return scene


def parse(text):
    key, _, value = unicodedata.normalize("NFKC", text).partition(":")
    return re.sub(r"\s", "", key), value.strip()


def groups(lines, cert):
    """Match only nearby, left-aligned rows. A repeated key starts another subject."""
    keys = CERT if cert else LABEL
    fields = []
    stamps = []
    for line in sorted(lines, key=lambda l: l["bbox"][1]):
        key, value = parse(line["text"])
        if key == "作废":
            stamps.append(line)
            continue
        if key not in keys:
            continue
        kind = keys[key]
        x, y, _, bottom = line["bbox"]
        height = bottom - y
        candidates = []
        for group in fields:
            last = list(group.values())[-1][1]["bbox"]
            if abs(x-last[0]) <= min(0.09, 1.6*height) and -0.4*height <= y-last[3] <= 1.8*height:
                candidates.append(group)
        if len(candidates) == 1 and kind not in candidates[0]:
            group = candidates[0]
        else:
            group = {}
            fields.append(group)
        group[kind] = (value, line)
    for stamp in stamps:
        x, y, r, b = stamp["bbox"]
        nearby = [g for g in fields if any(
            box[0] <= (x+r)/2 <= box[2]+0.12 and box[1]-0.06 <= (y+b)/2 <= box[3]+0.06
            for _, row in g.values() for box in [row["bbox"]])]
        for g in (nearby if len(nearby)==1 else fields):
            g["certificate_void" if cert else "label_void"] = (True if len(nearby)==1 else None, stamp)
    return fields or [{}]


def extract(scene, role):
    cert = role == "certificate_pages"
    lines = scene["lines"]
    fields = []
    titles = {parse(row["text"])[0]: row for row in lines if row["confidence"] >= MIN_CONFIDENCE}
    template = any(t.startswith("包装资料/") for t in titles)
    if cert and ("说明书" in titles or template):
        lines = []
    for i, group in enumerate(groups(lines, cert)):
        sid = f'{"certificate" if cert else "label"}-{i}'

        def add(kind, value, text, box=None, confidence=None):
            fields.append(dict(kind=kind, subject_id=sid, value=value, observed_text=text,
                               state="known" if value is not None else "unreadable",
                               bbox=box, confidence=confidence))

        for kind in dict.fromkeys([*(CERT if cert else LABEL).values(), *group]):
            if kind not in group:
                add(kind, None, "未能确认该字段")
                continue
            value, row = group[kind]
            if not value or row["confidence"] < MIN_CONFIDENCE:
                value = None
            elif kind == "covered_models":
                value = [v.strip() for v in re.split(r"[,、;/；，\n]+", value) if v.strip()] or None
            add(kind, value, row["text"], row["bbox"], row["confidence"])
        if cert:
            continue
        # A merchant-selected tag or an explicit carrier heading can identify
        # a tag. Text geometry alone cannot verify a physical connection.
        tag = titles.get("附签") or titles.get("固定附签")
        package = titles.get("外包装标签")
        carrier = None
        # In the standardized exercise layout a separate "外包装" caption
        # marks the package block. Do not generalize this to arbitrary photos.
        rows = [row["bbox"] for key, (_, row) in group.items() if key in LABEL.values()]
        region = ([min(b[0] for b in rows), min(b[1] for b in rows),
                   max(b[2] for b in rows), max(b[3] for b in rows)] if rows else None)
        if rows and (role == "tag_photos" or tag) and not package:
            carrier = "attached_tag"
        elif rows and package and not tag and role == "package_photos":
            carrier = "outer_package"
        elif template and rows and role == "package_photos" and not tag and not package:
            caption = titles.get("外包装")
            if caption and region[0] > caption["bbox"][2] + 0.15:
                carrier = "attached_tag"
            elif not caption and region[0] < 0.3:
                carrier = "outer_package"
        heading = tag or package or {}
        if template and not heading and carrier:
            heading = {"text":"标准版式 · " + ("外包装旁的独立附签" if carrier=="attached_tag" else "包装主体标签")}
        add("carrier", carrier, heading.get("text") or ("申报材料为附签" if carrier else "载体位置未确认"),
            region or heading.get("bbox"), heading.get("confidence"))
        if carrier == "attached_tag":
            add("tag_connected", None, "请核对附签和包装的实际连接处")
    return {"observation": "；".join(f["observed_text"] for f in fields), "bbox": None, "fields": fields}
