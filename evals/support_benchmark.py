"""Compare child sizes on dev, then run the selected configuration once on holdout."""
import hashlib
import json
from pathlib import Path
from statistics import mean
from time import perf_counter

from app.support.index import ROOT, build, chunks, encoder, retrieve
from support import CASES

# New questions and sections disjoint from the development probes.
TEST = {
    "3196690250417921": [
        ("刊登商品应该使用哪种语言？", "Language"),
        ("商品详情中第三方品牌名称怎么填？", "Brand"),
        ("服装商品上架要提供哪些尺码信息？", "Product Sizing"),
        ("如何选择正确的商品类目？", "Product Category"),
        ("商品价格怎么设置？", "Product Pricing"),
    ],
    "5203348292765486": [
        ("产品质量投诉申诉的合规文件要用什么格式？", "Compliance Documentation"),
        ("质量违规会受到什么处罚？", "Enforcement Actions"),
        ("商品质量问题会怎样被标记？", "Flagging of Product Quality Issues"),
    ],
    "1418345612003114": [
        ("智能耳机的外包装有何规定？", "Packaging Requirements"),
        ("电子产品的供应商符合性声明 SDoC 是什么？", "Supplier’s Declaration of Conformity (SDoC)"),
    ],
    "1707918207813422": [("哪些商品需要类目资质？", "Which Products Need Category Qualification?")],
    "2297870046414638": [("危险品违规如何申诉？", "Enforcement Actions and Appeals")],
}


def score(cases, collection, method):
    traces = []
    for source, pairs in cases.items():
        for question, section in pairs:
            start = perf_counter()
            hits = retrieve(question, method, collection=collection)
            ms = round(1000*(perf_counter()-start), 2)
            ranking = [[hit["source"],hit["section"]] for hit in hits]
            rank = next((i for i,key in enumerate(ranking,1) if key == [source,section]),0)
            context = "\n".join(r["context"] for r in hits)
            traces.append(dict(question=question, gold=[source,section], rank=rank, top=ranking,
                               context_tokens=len(encoder()[0].encode(context).ids), ms=ms))
    result = dict(n=len(traces), hits=sum(bool(t["rank"]) for t in traces),
                  mrr=round(mean(1/t["rank"] if t["rank"] else 0 for t in traces),4),
                  context_tokens=round(mean(t["context_tokens"] for t in traces),1))
    print(method, result,flush=True)
    return dict(**result,traces=traces)


def main():
    docs = sorted((ROOT/"articles").glob("*.json"))
    digest = hashlib.sha256(b"".join(d.read_bytes() for d in docs)).hexdigest()
    available = {(r["source"],r["section"]) for d in docs for r in chunks(json.loads(d.read_text()))}
    def targets(cases):
        return {(source,section) for source,pairs in cases.items() for _,section in pairs}
    missing = (targets(CASES) | targets(TEST)) - available
    if missing or targets(CASES) & targets(TEST):
        raise ValueError(f"check missing or overlapping targets: {missing}")
    dev = {}
    for size in (320,650,960):
        collection,count = build(size,publish=False)
        print(size,count,flush=True)
        dev[size] = dict(collection=collection, chunks=count, **score(CASES,collection,"hybrid"))
    # Lexicographic criteria predeclared before evaluating held-out questions.
    best = max(dev,key=lambda k:(dev[k]["hits"],dev[k]["mrr"],-dev[k]["context_tokens"]))
    print("selected",best,flush=True)
    test = {m:score(TEST,dev[best]["collection"],m) for m in ("bm25","dense","hybrid")}
    out = dict(corpus_sha256=digest,dev=dev,selected=best,test=test)
    Path("evals/results/support.json").write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n")


if __name__ == "__main__":
    main()
