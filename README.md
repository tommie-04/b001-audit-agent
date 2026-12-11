# 商品合规审核 Agent

面向平台运营的多模态审核项目。Python 规则引擎加载任务指定的 B001 版本，核对商品申报、包装标签、附签和证明文件，并输出可回查的审核证据。

当前实现了数据契约、规则产物导入及 80、90、100 mm 的边界测试。FastAPI、Pi、MCP 和存储链路以 [设计文档](docs/superpowers/specs/2026-12-11-b001-audit-design.md) 为准，开发与验收顺序见 [实施计划](docs/superpowers/plans/2026-12-11-b001-audit-implementation.md)。

## 运行规则测试

需要 Python 3.12 与 uv。

```bash
uv sync --project backend --python 3.12
uv run --project backend pytest backend/tests/unit/test_b001.py -q
```

测试使用独立构造的事实，覆盖版本阈值、证明有效期、同标签关联、区域校验和跨运行证据校验。题包由使用者在本机提供。
