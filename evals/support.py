"""Small, manually authored section retrieval probe. No model answers or merchant data."""
from time import perf_counter
from statistics import median
from app.support.index import retrieve

CASES = {
    "1418345612003114": [
        ("电子产品经销商的进货发票要提供哪些信息？","Purchase Invoice"),
        ("儿童电子产品还要提供什么证明？","Requirements to Sell Electronic Children's Products"),
        ("如何申报 FCC 合规信息？","How to Declare FCC Compliance"),
        ("FCC ID 在哪里找？","FCC ID"),
        ("能不能宣称有电气安全认证？","Electrical Safety Claims")],
    "3196690250417921": [
        ("商品标题怎么写？","Product Title"),("商品主图和视频有什么限制？","Images and Videos"),
        ("商品描述里需要包含什么？","Product Description"),("包裹重量和尺寸如何填写？","Package Weight and Dimension"),
        ("多件装和套装怎么上架？","Bundles and Multipacks"),("同一商品不同规格如何发布？","Product Variations")],
    "1707918207813422": [
        ("类目资质申请被拒绝怎么办？","If Your Application Is Rejected"),
        ("如何申请类目资质？","How to Apply"),("申请资质时产品照片需要展示什么？","Product Photos")],
    "5203348292765486": [
        ("产品质量整改计划怎么写？","Corrective Action Plan"),
        ("对温度敏感的商品如何管理保质期？","Temperature-Sensitive and Expiration-Dated Products"),
        ("平台如何做产品检测？","Product Inspection and Testing")],
    "2297870046414638": [
        ("危险品有哪些例子？","Examples of Dangerous Goods"),
        ("如何判断我的商品是不是危险品？","Determining if Your Product Is a Dangerous Good")],
    "3238037484275457": [("什么商品只允许受邀商家销售？","Invite-Only Approval")],
}


if __name__ == "__main__":
    from app.support.index import ROOT, chunks
    import json
    for source,pairs in CASES.items():
        rows = list(chunks(json.loads((ROOT/"articles"/(source+".json")).read_text())))
        for _, section in pairs:
            if not any(row["section"] == section for row in rows):
                raise ValueError("missing source section: "+section)
    retrieve("warmup")
    for method in ("bm25","dense","hybrid"):
        times, ranks = [], []
        for source, pairs in CASES.items():
            for query, section in pairs:
                start = perf_counter()
                rows = retrieve(query, method)
                times.append(1000*(perf_counter()-start))
                ranks.append(next((i for i,r in enumerate(rows,1)
                                   if r["source"]==source and r["section"]==section),0))
        print(method, "n",len(ranks),"hit@4",sum(map(bool,ranks)),
              "mrr@4",round(sum(1/i for i in ranks if i)/len(ranks),3),"median_ms",round(median(times),2))
