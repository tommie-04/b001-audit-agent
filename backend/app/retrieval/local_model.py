"""Revision-pinned Chinese BGE encoder with offline-only inference."""
from functools import lru_cache
import hashlib
import os
from pathlib import Path

MODEL_ID = "Xenova/bge-small-zh-v1.5"
REVISION = "75c43b069aac4d136ba6bc1122f995fedcfd2781"
MODEL_FILES = {
    "model_quantized.onnx": "15b717c382bcb518ba457b93ea6850ede7f4f1cd8937454aa06972366cd19bcc",
    "tokenizer.json": "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
}
QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："


@lru_cache(maxsize=1)
def load_model(directory: str):
    import onnxruntime as rt
    from tokenizers import Tokenizer

    root = Path(directory)
    for name, expected in MODEL_FILES.items():
        with (root / name).open("rb") as handle:
            actual = hashlib.file_digest(handle, "sha256").hexdigest()
        if actual != expected:
            raise ValueError(f"embedding file checksum mismatch: {name}")
    tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
    options = rt.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    session = rt.InferenceSession(str(root / "model_quantized.onnx"), sess_options=options,
                                  providers=["CPUExecutionProvider"])
    return tokenizer, session


def encode(texts, *, query=False):
    import numpy as np

    tokenizer, session = load_model(os.environ["AUDIT_EMBEDDING_DIR"])
    vectors = []
    for start in range(0, len(texts), 8):
        rows = tokenizer.encode_batch([(QUERY_PREFIX + text if query else text)
                                       for text in texts[start:start + 8]])
        feeds = {name: np.asarray([getattr(row, field) for row in rows], dtype=np.int64)
                 for name, field in (("input_ids", "ids"), ("attention_mask", "attention_mask"),
                                     ("token_type_ids", "type_ids"))}
        cls = session.run(["last_hidden_state"], feeds)[0][:, 0, :]
        vectors.extend((cls / np.linalg.norm(cls, axis=1, keepdims=True)).tolist())
    return vectors
