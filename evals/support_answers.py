"""Offline answer and citation probes using the same services as the chat API."""
import os
import re
from app.support.answers import Ask, answer

# question, version, previous, expected source section, required answer terms
CHECKS = [
    ("电子产品经销商的进货发票要提供哪些信息？", None, None, "Purchase Invoice", ("365","制造商")),
    ("多久以内开具的才可以？", None, "电子产品经销商的进货发票要提供哪些信息？", "Purchase Invoice", ("365",)),
    ("商品标题怎么写？", None, None, "Product Title", ("品牌","产品类型")),
    ("类目资质申请被拒绝怎么办？", None, None, "If Your Application Is Rejected", ("重新提交",)),
    ("B001.2 对附签有什么要求？","3.0",None,"B001.2",("100","连接关系")),
    ("B001.2 对附签有什么要求？","3.1",None,"B001.2",("80","连接关系")),
    ("B001.1 型号、编号如何填？","3.1",None,"B001.1",("QLAB-",)),
    ("B001.3 需要什么材料？","3.0",None,"B001.3",("有效截止日",)),
    ("查询 B001.2",None,None,None,("咨询范围",)),
    ("B001.99 说了什么？","3.0",None,None,("编号",)),
    ("TikTok 商品标题要求","3.1",None,None,("美国站",)),
    ("3.1 附签要求","3.0",None,None,("切换",)),
]


def check(row):
    q,version,previous,section,terms = row
    result = answer(Ask(question=q,version=version,previous=previous),None)
    text = result["answer"]
    refs = [int(n) for n in re.findall(r"\[(\d+)\]",text)]
    sources = result["sources"]
    if not all(t in text for t in terms):
        return False
    if not section:
        return result["mode"] == "clarify" and not sources
    if not refs or not all(1<=i<=len(sources) for i in refs):
        return False
    return any(sources[i-1]["section"]==section and
               (not version or version in sources[i-1]["title"]) for i in refs)


if __name__ == "__main__":
    os.environ["SUPPORT_LLM"]="off"
    failed = [row[0] for row in CHECKS if not check(row)]
    print(len(CHECKS)-len(failed),"/",len(CHECKS),"failed",failed)
    raise SystemExit(bool(failed))
