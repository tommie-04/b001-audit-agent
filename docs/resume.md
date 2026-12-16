> 历史版本记录。当前使用 [Pi 与本地 OCR](local-pi.md)，最新结果请引用[本地评测](evaluation/local.md)。

## 商品合规审核 Agent｜多模态平台运营工作台

**项目简介**　面向平台审核员，核对商品申报、包装、附签与证明文件，支持 B001 双版本审核、原图证据定位与工具调用回放。同一份 90 mm 材料在 3.0 通过、3.1 驳回。

**技术栈**　Python、FastAPI、Pi Agent Core、MCP、Qdrant、PostgreSQL、Redis Streams、React、SSE。

- **Agent loop 与工具权限**　基于 Pi Agent Core 接入本地 Qwen，通过 MCP 执行条款检索、材料枚举和逐页取证。以本单页标识约束工具参数，按 run、attempt 与租约授权；本机 Qwen 端到端完成全部 20 个公开单元；90 mm 双版本各成功执行 4 次工具调用，保留耗时与证据引用。
- **版本化 Hybrid RAG**　按规则版本和产物摘要过滤，融合 BM25 与中文 BGE 双路召回。40 条冻结查询上 Recall@4 从 BM25 的 87.92%、纯向量的 89.58% 提至 90.00%，MRR@4 为 0.956；M2 本机单并发 800 次热检索 P95 为 8.38 ms。
- **视觉取证与规则回归**　将字段文字、可读状态及区域交给规则引擎，核验附签连接、同标签字段和证明有效期。20 个公开 B001 单元上，整页 OCR 基线联合正确 11/20，引入版面分析与区域重读后达 20/20；逐页评测中 116/116 个可读字段满足同材料、同页、同文本且 IoU ≥ 0.5。
- **任务恢复与可追溯执行**　用 PostgreSQL 保存证据、checkpoint 与事件，结合事务 Outbox、Redis Streams 和租约支持异步投递、幂等恢复。12 项权限、租约、重投与 SSE 回归全部通过；React 支持断线续读、双版本并排复核和字段级原图定位。

[公开工作台](https://tommie-04.github.io/b001-audit-agent/) · [每一条的代码与面试追问](interview.md) · [真实模型双版本运行记录](../evals/results/live-90mm.json)
