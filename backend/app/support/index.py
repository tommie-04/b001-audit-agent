"""Merchant policy index. Independent of the audit policy store."""
import hashlib
import json
import os
from functools import lru_cache
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import models as m
from app.retrieval.index import sparse_vectors
from app.retrieval.search import client, tokens, token_id

ROOT = Path(os.getenv("SUPPORT_DIR", Path(__file__).resolve().parents[3] / "local-data/support"))
ALIAS = "merchant_us_e5_v1"
REV = "761b726dd34fb83930e26aab4e9ac3899aa1fa78"
FILES = {"model_quantized.onnx": "f80102d3f2a1229f387d3c81909990d8945513e347b0eab049f7de3c6f98c193",
         "tokenizer.json": "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"}


@lru_cache
def encoder():
    import onnxruntime as ort
    from tokenizers import Tokenizer
    for name, sha in FILES.items():
        if hashlib.sha256((ROOT / "model" / name).read_bytes()).hexdigest() != sha:
            raise ValueError("support_model_checksum")
    tok = Tokenizer.from_file(str(ROOT / "model/tokenizer.json"))
    tok.enable_padding(pad_id=1, pad_token="<pad>")
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 3
    return tok, ort.InferenceSession(str(ROOT / "model/model_quantized.onnx"), opts)


def encode(texts, query=False):
    import numpy as np
    tok, session = encoder()
    batch = tok.encode_batch([("query: " if query else "passage: ") + t for t in texts])
    ids = np.array([b.ids for b in batch])
    if ids.shape[1] > 512:
        raise ValueError("support_token_limit")
    mask = np.array([b.attention_mask for b in batch])
    vec = session.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
    summed = (vec * mask[:, :, None]).sum(axis=1)
    return (summed / np.linalg.norm(summed, axis=1, keepdims=True)).tolist()


def split(text, size=650):
    if size < 2:
        raise ValueError("invalid_chunk_size")
    while len(text) > size:
        end = max(text.rfind(sep, size//2, size) for sep in ("\n", ". ", "。"))
        end = end+1 if end >= 0 else size
        yield text[:end].strip()
        text = text[end:].strip()
    if text:
        yield text


def chunks(doc, size=650):
    section, parts, page = "Overview", [], None
    sha = hashlib.sha256(json.dumps(doc["blocks"], ensure_ascii=False).encode()).hexdigest()
    for i, (kind, text) in enumerate([*doc["blocks"], ("heading", "")]):
        if kind not in ("heading", "page"):
            parts.append(text.strip())
            continue
        body = "\n".join(parts).strip()
        if body:
            parent = f"{doc['id']}:{i}"
            children = list(split(body, size))
            for j, child in enumerate(children):
                yield dict(source=doc["id"], title=doc["title"], url=doc["url"], page=page,
                           retrieved=doc["retrieved"], sha256=sha, section=section, parent=parent,
                           part=j, text=child, context=body if len(body)<=1800 else "\n".join(children[max(0,j-1):j+2]),
                           market="US", platform="tiktok")
        parts = []
        if kind == "page":
            page = int(text)
        else:
            section = text


def build(size=650, *, publish=True):
    docs = [json.loads(p.read_text()) for p in sorted((ROOT/"articles").glob("*.json"))]
    rows = [r for d in docs for r in chunks(d, size)]
    if not rows:
        raise ValueError("no_support_articles")
    texts = [f"{r['title'][:100]} / {r['section'][:100]}\n{r['text']}" for r in rows]
    digest = hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()[:16]
    name = f"{ALIAS}_{digest}" if publish else f"{ALIAS}_eval_{digest}"
    db = client()
    if not db.collection_exists(name):
        db.create_collection(name, vectors_config={"dense":m.VectorParams(size=384,distance=m.Distance.COSINE)},
                             sparse_vectors_config={"bm25":m.SparseVectorParams()})
    weights = list(sparse_vectors(texts))
    for start in range(0,len(rows),8):
        dense = encode(texts[start:start+8])
        db.upsert(name,points=[m.PointStruct(id=str(uuid5(NAMESPACE_URL,f"{name}/{start+j}")),
            vector={"dense":v,"bm25":weights[start+j]},payload=rows[start+j]) for j,v in enumerate(dense)],wait=True)
    if db.count(name, exact=True).count != len(rows):
        raise ValueError("support_index_incomplete")
    if not publish:
        return name, len(rows)
    aliases = {a.alias_name:a.collection_name for a in db.get_aliases().aliases}
    if aliases.get(ALIAS) != name:
        ops = [m.DeleteAliasOperation(delete_alias=m.DeleteAlias(alias_name=ALIAS))] if ALIAS in aliases else []
        db.update_collection_aliases(ops+[m.CreateAliasOperation(create_alias=m.CreateAlias(collection_name=name,alias_name=ALIAS))])
    print(dict(collection=name, documents=len(docs), chunks=len(rows)))


GLOSSARY = {"发票":"purchase invoice","经销商":"reseller","电子产品":"electronic products",
            "锂电池":"lithium battery","危险品":"dangerous goods","商品标题":"product title",
            "翻新":"refurbished","资质":"qualification","主图":"main image","儿童":"children",
            "商品描述":"product description","禁售":"prohibited","限售":"restricted"}


def retrieve(query, method="hybrid", limit=4, *, collection=ALIAS):
    branches = []
    if method in ("dense","hybrid"):
        branches.append(("dense",encode([query],query=True)[0]))
    if method in ("bm25","hybrid"):
        expanded = query+" "+" ".join(v for k,v in GLOSSARY.items() if k in query)
        ids = sorted({token_id(t) for t in tokens(expanded)})
        if ids:
            branches.append(("bm25",m.SparseVector(indices=ids,values=[1.]*len(ids))))
    if not branches:
        return []
    params = dict(query=branches[0][1],using=branches[0][0])
    if len(branches)>1:
        params = dict(prefetch=[m.Prefetch(query=v,using=n,limit=20) for n,v in branches],
                      query=m.FusionQuery(fusion=m.Fusion.RRF))
    hits = client().query_points(collection_name=collection,limit=20,with_payload=True,**params).points
    parents = {}
    for hit in hits:
        row = hit.payload
        parents.setdefault((row["parent"],row["context"]),row)
    return list(parents.values())[:limit]


if __name__ == "__main__":
    build()
