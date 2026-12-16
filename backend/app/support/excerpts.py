"""Local reading notes. Only show a note when its supporting passage is present."""
import re

NOTES = (
    ("发票|票据|invoice", "Purchase Invoice", ("manufacturer", "365 days", "company name and address", "describe", "language supported"),
     "电子产品经销商应提供制造商开具的清晰进货发票。发票须在近 365 天内开具，注明供应商公司名称、地址及所售电子产品，并使用平台支持的语言。"),
    ("发票|票据|invoice", "Purchase Invoice", ("past 12 months", "screenshots", "Supplier name"),
     "通用资质指南要求核对供应商信息、近 12 个月内的购买日期及与商品一致的明细。截图通常不被接受。"),
    ("标题|title", "Product Title", ("brand", "product type", "item identification"),
     "标题应准确简洁，包含经授权的品牌、产品类型和识别商品所需的关键信息。"),
    ("驳回|被拒|重新申请|没通过", "If Your Application Is Rejected", ("Qualification Center","Resubmit"),
     "在资质中心打开被拒类目，查看原因并核对类目政策。更新或替换材料后，点击 Resubmit 重新提交。"),
    ("照片|实拍|资质图", "Product Photos", ("full product","packaging","unedited"),
     "请提供清晰、未经编辑的实拍图，展示商品全貌、包装、标签、厂商信息及适用的安全标识。"),
    ("整改|质量申诉", "Corrective Action Plan", ("Root Cause Analysis", "Corrective Actions"),
     "整改计划应分析质量问题的根本原因，并列出已经采取或计划采取的具体改进措施。"),
    ("主图|视频|商品图", "Images and Videos", ("accurately represent", "actually receive"),
     "商品图片和视频应如实展示所售商品，与买家实际收到的商品相符。"),
    ("资质|申请", "How to Apply", ("review the policy", "Gather all required documents"),
     "提交申请前，先查对应商品类型的政策，再备齐所要求的证明材料。"),
)


def excerpt(query, sources):
    for pattern, section, anchors, note in NOTES:
        if re.search(pattern, query, re.I):
            for i, source in enumerate(sources, 1):
                if source.get("section")==section and all(a in source["context"] for a in anchors):
                    return f"{note} [{i}]"
    return ""
