"""A single CPU predictor. The request body is a PNG, never a URL or path."""
from io import BytesIO
from threading import Lock

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from paddleocr import PaddleOCR
from PIL import Image, UnidentifiedImageError

app = FastAPI(docs_url=None, redoc_url=None)
MODEL = "PP-OCRv5_mobile"
predictor = PaddleOCR(
    text_detection_model_name=MODEL + "_det",
    text_detection_model_dir=f"/app/{MODEL}_det_infer",
    text_recognition_model_name=MODEL + "_rec",
    text_recognition_model_dir=f"/app/{MODEL}_rec_infer",
    use_doc_orientation_classify=False, use_doc_unwarping=False,
    use_textline_orientation=False, text_rec_score_thresh=0.0,
    device="cpu", enable_mkldnn=False, cpu_threads=2,
)
lock = Lock()


@app.get("/health")
def health():
    return {"model": MODEL}


def recognize(data):
    try:
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            w, h = image.size
            if w*h > 16_000_000 or max(w, h) > 8192:
                raise HTTPException(413)
            pixels = np.ascontiguousarray(np.asarray(image.convert("RGB"))[:, :, ::-1])
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise HTTPException(422) from None
    with lock:
        result = predictor.predict(pixels)[0]
    lines = []
    for text, score, box in zip(result["rec_texts"], result["rec_scores"], result["rec_boxes"], strict=True):
        x, y, r, b = map(int, box)
        if text.strip() and 0 <= x < r <= w and 0 <= y < b <= h:
            lines.append(dict(text=text.strip(), confidence=round(float(score), 5),
                              bbox=[x/w, y/h, r/w, b/h]))
    return {"model": MODEL, "lines": lines}


@app.post("/recognize")
async def read(request: Request):
    data = bytearray()
    async for part in request.stream():
        if len(data) + len(part) > 10 * 1024**2:
            raise HTTPException(413)
        data.extend(part)
    return await run_in_threadpool(recognize, data)
