"""Draft-only suggestions and bounded PDF rasterization."""
import base64
from io import BytesIO
from threading import Lock

import httpx
import pypdfium2 as pdfium
from fastapi import HTTPException

from app.png import MAX_BYTES, valid_png
from app.tools import ocr

# PDFium may not be used concurrently from FastAPI threadpool workers.
_pdf_lock = Lock()
FIELDS = {"型号": "declared_model", "商品型号": "declared_model", "产品型号": "declared_model",
          "商品品类": "category", "品类": "category", "供电方式": "power_mode", "销售市场": "market"}


def suggest(image):
    if not valid_png(image):
        raise HTTPException(422, 'invalid_png')
    try:
        lines = ocr.recognize(image, 28)["lines"]
    except (httpx.HTTPError, ValueError, KeyError):
        raise HTTPException(503, "local_ocr_required") from None
    values = {}
    for line in lines:
        key, value = ocr.parse(line["text"])
        if key in FIELDS and line["confidence"] >= ocr.MIN_CONFIDENCE and value and len(value) <= 80:
            values.setdefault(FIELDS[key], set()).add(value)
    return {k: next(iter(v)) for k, v in values.items() if len(v) == 1}


def render_pdf(data):
    if len(data) > MAX_BYTES or not data.startswith(b'%PDF-'):
        raise HTTPException(422, 'invalid_pdf')
    pages = []
    try:
        with _pdf_lock, pdfium.PdfDocument(data) as document:
            if not 1 <= len(document) <= 8:
                raise ValueError()
            for page in document:
                w, h = page.get_size()
                if not (0 < w <= 4096 and 0 < h <= 4096 and w*h <= 4_000_000):
                    raise ValueError()
                with BytesIO() as buf:
                    page.render(scale=2).to_pil().save(buf, "PNG")
                    image = buf.getvalue()
                if not valid_png(image):
                    raise ValueError()
                pages.append(base64.b64encode(image).decode())
                page.close()
        return pages
    except (pdfium.PdfiumError, ValueError, RuntimeError, OSError):
        raise HTTPException(422, "invalid_pdf") from None
