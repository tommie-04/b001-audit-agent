"""Fetch pinned public multilingual E5 artifacts, with checksum validation."""
from hashlib import sha256
import httpx
from app.support.index import FILES, REV, ROOT

dest = ROOT/"model"
dest.mkdir(parents=True,exist_ok=True)
for name, digest in FILES.items():
    path = dest/name
    if path.exists() and sha256(path.read_bytes()).hexdigest()==digest:
        continue
    remote = ("onnx/" if name.endswith(".onnx") else "")+name
    url = f"https://huggingface.co/Xenova/multilingual-e5-small/resolve/{REV}/{remote}"
    temp = dest/(name+".part")
    with httpx.stream("GET",url,follow_redirects=True,timeout=90) as response:
        response.raise_for_status()
        with temp.open("wb") as f:
            for block in response.iter_bytes():
                f.write(block)
    if sha256(temp.read_bytes()).hexdigest()!=digest:
        raise ValueError("model_digest_mismatch")
    temp.replace(path)
