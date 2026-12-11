"""Generate a frozen, independently drawn B001 regression set. Needs Pillow and a CJK font."""
import argparse
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# Truth is frozen from rule semantics before either inference pass. No OCR output is read here.
SCENARIOS = {
    "normal": ("pass", "pass"), "boundary80": ("pass", "reject"), "boundary100": ("reject", "reject"),
    "label_conflict_expired": ("ambiguous", "ambiguous"), "void_label": ("pass", "pass"),
    "cert_conflict": ("ambiguous", "ambiguous"), "separate_fields": ("reject", "reject"),
    "mismatch_masked": ("reject", "reject"), "broken_link": ("ambiguous", "ambiguous"),
    "missing_proof": ("reject", "reject"), "unknown_market": ("ambiguous", "ambiguous"),
    "outside_scope": ("pass", "pass"),
}


def write_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records))


def build(args):
    rng = random.Random(5173)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    for name in ("01_规则包", "02_协议与评分"):
        link = out / name
        if not link.exists():
            link.symlink_to((args.pack / name).resolve(), target_is_directory=True)
    root = out / "03_公开开发集"
    ins = root / "inputs"
    tasks, truth = [], []
    for i, (name, labels) in enumerate(SCENARIOS.items()):
        sample = f"holdout-{i: 02d}"
        model = f"LUX-{rng.randrange(200, 980)}"
        number = f"QLAB-{rng.randrange(100000, 980000)}"
        label = ["型号：" + model, "材料编号：" + number]
        certificate = ["材料编号：" + number, "覆盖型号：" + model, "有效起始日：2030-03-02", "有效截止日：2031-03-02"]
        scopes = {"market": "Q", "category": "桌面灯", "power_mode": "可充电", "declared_model": model,
                  "package_longest_edge_mm": {"boundary80": 80, "boundary100": 100, "broken_link": 66}.get(name, 180)}
        pack_groups = [label.copy()]
        cert_groups = [certificate.copy()]
        if name == "label_conflict_expired":
            pack_groups.append([label[0], "材料编号：QLAB-000001"])
            cert_groups[0][-1] = "有效截止日：2025-06-16"
        if name == "void_label":
            pack_groups.append(["作废", label[0], "材料编号：QLAB-000001"])
        if name == "cert_conflict":
            cert_groups.append(certificate[:-1] + ["有效截止日：2032-02-03"])
        if name == "separate_fields":
            pack_groups = [[label[0]], [label[1]]]
        if name == "mismatch_masked":
            pack_groups[0][0] = "型号："
            cert_groups[0][0] = "材料编号：QLAB-000002"
        if name == "missing_proof":
            cert_groups = []
        if name == "unknown_market":
            del scopes["market"]
        if name == "outside_scope":
            scopes["category"] = "落地灯"
        materials, pages = [], []

        def render(groups, cert, page):
            w, h = 1120, 780
            shift = rng.randrange(16, 55)
            image = Image.new("RGB", (w, h), (250, 248, 241))
            d = ImageDraw.Draw(image)
            font = ImageFont.truetype(str(args.font), rng.choice((26, 29, 31)))
            d.text((45, 32), "证明文件 / 正面" if cert else "包装资料 / 正面", font=font, fill="#283742")
            tag = not cert and name in ("boundary80", "boundary100", "broken_link")
            if tag:
                d.rectangle((35, 112, 314, 640), outline="#58666c", width=3)
                d.text((57, 135), "外包装", font=font, fill="#283742")
            evidence = []
            y = 120 + shift
            for group in groups:
                x = 432 if tag else 65 + shift
                dy = 57
                d.rectangle((x, y, 1050, y + len(group) * dy + 8), fill="#ffffff", outline="#5b6872", width=3)
                if tag and name != "broken_link":
                    d.line((314, y + 20, x, y + 39), fill="#36434a", width=4)
                for j, line in enumerate(group):
                    xy = (x + 18, y + j * dy + 8)
                    d.text(xy, line, font=font, fill="#202e38")
                    box = d.textbbox(xy, line, font=font)
                    readable = True
                    if line == "型号：":
                        d.rectangle((box[2], box[1], box[2] + 120, box[3]), fill="#888c90")
                        box = (box[0], box[1], box[2] + 120, box[3])
                        readable = False
                    evidence.append(dict(text=line, readable=readable, bbox=[
                                    box[0] / w, box[1] / h, box[2] / w, box[3] / h]))
                y += len(group) * dy + 56
            kind = "proof" if cert else "pack"
            mid = f"{sample}-{kind}-{page}"
            path = Path("assets", sample, f"{kind}-{page}.png")
            (ins / path).parent.mkdir(parents=True, exist_ok=True)
            image.save(ins / path)
            materials.append(dict(material_id=mid, role="certificate_pages" if cert else "package_photos",
                                  relative_path=str(path), media_type="image/png", page_index=page))
            pages.append(dict(material_id=mid, page_index=page, visible_facts=evidence))
        render(pack_groups, False, 1)
        for j, group in enumerate(cert_groups):
            render([group], True, j + 1)
        for version, label_name in zip(("3.0", "3.1"), labels):
            base = dict(audit_unit_id=f"{sample}-{version}", sample_id=sample,
                        rule_id="B001", rule_version=version)
            tasks.append(base | dict(metadata=scopes, review_date="2031-03-02", materials=materials))
            applicability = {"outside_scope": "not_applicable",
                             "unknown_market": "unknown"}.get(name, "applicable")
            truth.append(base | dict(label=label_name, applicability=applicability,
                                     case_name=name, evidence=pages))
    write_jsonl(ins / "audit_inputs.jsonl", tasks)
    write_jsonl(root / "references/audit_gold.jsonl", truth)
    print(f"{len(tasks)} units, {len(SCENARIOS)} scenarios, seed=5173, {out}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pack", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--font", type=Path, default=Path("/System/Library/Fonts/Hiragino Sans GB.ttc"))
    build(p.parse_args())
