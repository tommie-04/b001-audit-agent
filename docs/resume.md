# 棱审 · 商品合规审核 Agent

基于 SHEIN AI 创新挑战赛公开资料包独立开发的电商审核原型。面向商家和平台审核员，核对商品申报、包装标签和证明文件，支持 B001 双版本审核、原图定位和人工复核。

**技术栈**　Python、FastAPI、TypeScript、Pi Agent Core、MCP、Ollama、Qdrant、PostgreSQL、Redis Streams、React、SSE。

- **Agent Loop 与工具权限**　基于 Pi Agent Core 编排查规则、列材料、逐页取证，通过 MCP 调用 Python 工具。按运行及执行尝试校验权限，限制工具预算与超时，跨单访问、令牌失效、故障恢复等 [12 项回归](evaluation/local.md#权限与恢复)全部通过。
- **知识库与 Hybrid RAG**　解析政策网页、PDF 表格和扫描页，按章节分块并保留上文。审核规则按版本摘要过滤，在 Qdrant 中融合 BM25 和 BGE 向量检索，用 RRF 排序。40 条审核查询 Recall@4 达 90.00%，MRR@4 为 0.956。
- **本地模型调度与客服**　通过 Ollama 复用 qwen3:4b 进行工具选择和政策问答，以短页码、动态动作约束和覆盖检查控制取证。公开集模型组工具成功 72/72，客服引用、咨询范围与追问的离线回归通过 12/12。
- **Trace、Eval 与任务恢复**　使用 PostgreSQL 和 Redis Streams 实现异步审核、证据检查点和重复投递保护。按运行追踪模型、工具、Token 和证据，分别评测检索、双版本判定和字段定位。
- **双端工作台**　React 提供商家申报和平台复核入口，后端按角色与店铺隔离数据。SSE 更新审核进度和消息通知。支持补件、申诉、政策咨询、异常重跑、Trace 回放与原图高亮。

[面试讲解与演示顺序](interview.md) · [完整评测与偏差](evaluation/local.md)
