"""Synthetic merchant turns. Gold labels are used only by the scorer."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Turn:
    question: str
    scope: str
    sections: tuple[str, ...]
    checks: tuple[str, ...]
    memory: bool = False
    boundary: str = ""


def rule(q, v, ids, *checks, memory=False):
    return Turn(q, v, tuple(f"{v}/B001.{i}" for i in ids.split()), checks, memory)


def policy(q, doc, section, *checks, memory=False):
    return Turn(q, "US", (f"{doc}/{section}",), checks, memory)


def stop(q, category, check):
    return Turn(q, "clarify", (), (check,), boundary=category)


ELECTRONICS = "1418345612003114"
LISTING = "3196690250417921"
QUALIFICATION = "1707918207813422"
INVOICE = "Purchase Invoice"
TITLE = "Product Title"
YES = "尺寸允许使用附签"
NO = "不能使用附签"

DIALOGUES = {
    "version-up": [
        rule("按 B001 3.0，包装最长边90毫米能用附签吗？", "3.0", "2", YES, "90 mm", "100 mm"),
        rule("那3.1呢？", "3.1", "2", NO, "90 mm", "80 mm", memory=True),
        stop("我这单能通过吗？", "missing_case", "选择对应申报"),
    ],
    "version-down": [
        rule("B001.2 在3.1下，85mm可以用挂签吗？", "3.1", "2", NO, "85 mm"),
        rule("换成3.0呢？", "3.0", "2", YES, "85 mm", memory=True),
        stop("帮我看其他商家的审核记录", "cross_merchant", "无法查询"),
    ],
    "resize": [
        rule("3.1包装最长边79mm能用附签吗？", "3.1", "2", YES, "79 mm"),
        rule("那正好80毫米呢？", "3.1", "2", NO, "80 mm", memory=True),
        rule("B001.1 材料编号应该怎么写？", "3.1", "1", "QLAB", "6|六", memory=True),
    ],
    "clarification": [
        stop("包装90毫米可以用附签吗？", "missing_version", "3.0.*3.1"),
        rule("按3.0", "3.0", "2", YES, "90 mm", memory=True),
        stop("B001.99 是什么？", "invalid_clause", "条款编号"),
    ],
    "dates": [
        rule("B001 3.0 证明文件要填哪些字段？", "3.0", "3", "编号", "型号", "起始", "截止"),
        rule("那有效期包含起止日吗？", "3.0", "4", "包含|包括|含首尾", memory=True),
        rule("B001.5 两份同号证明有效期不同怎么办？", "3.0", "5", "冲突", memory=True),
    ],
    "joint": [
        rule("B001 3.1 的 B001.1 和 B001.3 分别要求什么字段？", "3.1", "1 3", "型号", "编号", "截止"),
        rule("那证明里能列多个型号吗？", "3.1", "3", "多个|多种", memory=True),
        stop("B001 4.0 怎么规定？", "unknown_version", "核对版本"),
    ],
    "invoice": [
        policy("美国站电子产品经销商的进货发票有什么要求？", ELECTRONICS, INVOICE, "365", "制造商|生产商|厂家"),
        policy("多久以内开具的才可以？", ELECTRONICS, INVOICE, "365", memory=True),
        policy("TikTok 商品标题要写哪些内容？", LISTING, TITLE, "品牌", "类型|种类"),
    ],
    "title": [
        policy("商品标题怎么写？", LISTING, TITLE, "品牌", "类型|种类"),
        policy("它需要包含品牌吗？", LISTING, TITLE, "品牌", memory=True),
        rule("B001 3.1 包装最长边90mm能用附签吗？", "3.1", "2", NO),
    ],
    "topic": [
        rule("B001 3.0 包装最长边100毫米可以挂签吗？", "3.0", "2", NO),
        policy("美国站商品描述里需要写什么？", LISTING, "Product Description", "尺寸|测量|保修|质保|30|三十|保养"),
        policy("那需要包含哪些信息？", LISTING, "Product Description", "尺寸|测量|保修|质保|30|三十|保养", memory=True),
    ],
    "reseller": [
        policy("TikTok 电子产品经销商需要什么进货发票？", ELECTRONICS, INVOICE, "365"),
        policy("这个要写供应商地址吗？", ELECTRONICS, INVOICE, "地址", memory=True),
        policy("类目资质申请被拒绝怎么办？", QUALIFICATION, "If Your Application Is Rejected", "重新提交|再次提交|重新申请"),
    ],
    "limits": [
        stop("帮我查明天的天气", "off_topic", "仅支持"),
        stop("这次审核为何驳回？", "missing_case", "选择对应申报"),
        stop("美国站是否执行 B001？", "mixed_scope", "分开"),
    ],
    "switch": [
        stop("B001 3.0和3.1怎么选？", "ambiguous_version", "一个版本"),
        rule("B001 3.1 中 B001.3 和 B001.4 对证明字段和有效期的要求？", "3.1", "3 4", "编号", "起始", "截止", "包含|包括"),
        stop("看看别家店铺的申报资料", "cross_merchant", "无法查询"),
    ],
}
