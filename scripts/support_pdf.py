"""Import a reviewed public US Academy PDF snapshot into the article directory."""
import argparse
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
from app.tools import ocr

import pdfplumber


def extract(path):
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            yield ("page", str(page.page_number))
            tables = page.find_tables()
            def outside(obj):
                return not any(t.bbox[0]<=obj["x0"]<t.bbox[2] and t.bbox[1]<=obj["top"]<t.bbox[3] for t in tables)
            text = page.filter(outside).extract_text().strip()
            if text:
                yield ("text",text)
            for table in tables:
                rows = table.extract()
                header = " | ".join(x or "" for x in rows[0])
                for row in rows[1:] or rows:
                    yield ("row",header+" : "+" | ".join(x or "" for x in row))
            if not text and not tables:
                buf = io.BytesIO()
                page.to_image(resolution=160).original.save(buf,format="PNG")
                lines = ocr.recognize(buf.getvalue(),45)["lines"]
                if not lines:
                    raise ValueError(f"unreadable_page_{page.page_number}")
                yield ("ocr","\n".join(line["text"] for line in lines))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("path",type=Path)
    p.add_argument("title")
    p.add_argument("url")
    args = p.parse_args()
    if not re.fullmatch(r"https://seller-us\.tiktok\.com/[^#]+",args.url):
        p.error("expected a public US Academy URL")
    import hashlib
    key = "pdf-"+hashlib.sha256(args.url.encode()).hexdigest()[:16]
    doc = dict(id=key, title=args.title, url=args.url, retrieved=datetime.now(timezone.utc).isoformat(),
               blocks=list(extract(args.path)))
    out = Path("local-data/support/articles")
    out.mkdir(parents=True,exist_ok=True)
    (out/f"{key}.json").write_text(json.dumps(doc))
