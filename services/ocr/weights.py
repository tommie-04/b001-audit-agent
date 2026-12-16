"""Provision inference assets at image build time only."""
from hashlib import sha256
from http.client import IncompleteRead
from io import BytesIO
from pathlib import Path
import tarfile
from urllib.request import urlopen
import time

checksums = {
    "det":"50446e5d01ac2a73d5319c89513281f6578414c888c602f9af13f93feefffc58",
    "rec":"566b9512b34e34a9f0db54d87b51fa5a0b9ed2cf1ab7e49728cc0b8b5a64f414",
}
for kind, expected in checksums.items():
    name = f"PP-OCRv5_mobile_{kind}_infer"
    cache = Path(__file__).with_name(kind + ".tar")
    if cache.is_file():
        data = cache.read_bytes()
    else:
        url = f"https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/{name}.tar"
        for attempt in range(3):
            try:
                with urlopen(url, timeout=90) as response:
                    data = response.read()
                break
            except (OSError, IncompleteRead):
                if attempt == 2:
                    raise
                time.sleep(2**attempt)
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"model checksum mismatch: {name}")
    with tarfile.open(fileobj=BytesIO(data)) as archive:
        archive.extractall(filter="data")
