<div align="center">

# 棱审 · Lens Audit

**商品合规审核 Agent**

商家提交包装、附签和证明材料，平台逐页取证。审核员从判定条款回到原图，处理补件与复核。

![Python](https://img.shields.io/badge/Python-2e6798?style=flat-square&logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-147966?style=flat-square&logo=fastapi&logoColor=white) ![Pi Agent Core](https://img.shields.io/badge/Pi_Agent_Core-244e42?style=flat-square) ![MCP](https://img.shields.io/badge/MCP-39536f?style=flat-square) ![Ollama](https://img.shields.io/badge/Ollama-252f3c?style=flat-square&logo=ollama&logoColor=white) ![Qdrant](https://img.shields.io/badge/Qdrant-b43256?style=flat-square) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-31648b?style=flat-square&logo=postgresql&logoColor=white) ![React](https://img.shields.io/badge/React-136f84?style=flat-square&logo=react&logoColor=white)

**[打开公开工作台 ↗](https://tommie-04.github.io/b001-audit-agent/)** · [双端工作台](#双端工作台) · [逐页取证](#逐页取证) · [规则问答](#规则问答) · [多轮评测](#多轮评测)

</div>

[![商家提交商品材料](docs/screenshots/merchant-portal.png)](https://tommie-04.github.io/b001-audit-agent/)

## 双端工作台

**为什么同一盏台灯在两个版本下会得到不同的审核结果？**

打开「管理员登录」查看 **EDU-753**。这款台灯的包装最长边是 90 mm，标签固定在附签上。样例中已核实连接关系、型号和证明有效期。B001 3.0 允许小于 100 mm 的包装使用固定附签，3.1 从 80 mm 起要求使用外包装标签。审核员点击「复核证据」就能看到决定结果的 B001.2 条款和对应材料。

![同一份材料按 B001 3.0 通过、按 3.1 驳回](docs/screenshots/workbench.png)

商家提交一份材料，系统为每个规则版本分别创建运行记录。JWT 识别用户和角色，工作区隔离商家数据。原件写入对象存储，PostgreSQL 保存材料引用、规则摘要和结论。审核员要求补件时，商家可以在原申报中查看原因和进度。

![从商家提交到异步判定和 SSE 结果回传](docs/architecture/audit-flow.svg)

[商家与审核员入口](frontend/src/PortalPages.jsx) · [账号与角色](backend/app/accounts.py) · [异步任务](backend/app/worker.py) · [数据库设计](docs/database.md)

## 逐页取证

**Pi Agent Core 负责收集证据，Python 规则引擎负责作出判定。** Ollama 运行的 Qwen3 根据未读页和剩余预算选择下一步。JSON Schema 限定动作与参数，MCP 在执行前校验工作区、运行和材料归属。

![Pi 取证循环、调用预算和规则判定](docs/architecture/agent-loop.svg)

| MCP 工具 | 交付给下一步的信息 |
|---|---|
| `search_rules` | 本次审核版本的条款、适用范围与出处 |
| `list_materials` | 本单可访问的包装照、附签照与证明页代号 |
| `inspect_material` | PaddleOCR 提取的字段、页码、文字框与可读状态 |

[取证 Skill](docs/skills/b001/SKILL.md) 按材料类型组织操作指南，遇到同页多标签、附签连接模糊或证明缺页时，再查对应示例。审核员可按 `run_id` 回看模型轮次、工具调用、字段来源和人工决定。

| [核对证明页与条款](docs/screenshots/evidence.png) | [回放取证事件](docs/screenshots/trace.png) |
|:---:|:---:|
| ![材料与证据](docs/screenshots/evidence.png) | ![Agent 日志](docs/screenshots/trace.png) |

[Agent Loop](services/pi-runtime/src/agent.ts) · [参数约束](services/pi-runtime/src/model-request.ts) · [MCP 服务](backend/app/tools/mcp_server.py) · [判定引擎](backend/app/rules/b001.py)

## 规则问答

> 商家问「90 mm 的包装按 3.0 能用附签吗？」接着追问「那 3.1 呢？」

客服保留「90 mm」和「附签」，把检索范围切换到 3.1。BM25 匹配条款编号，向量检索匹配口语表达，RRF 合并两路候选。回答引用对应版本的原文。引用校验失败时，界面直接展示检索到的段落。

![规则入库与多轮混合检索](docs/architecture/retrieval.svg)

[规则索引](backend/app/retrieval/) · [政策问答](backend/app/support/answers.py) · [PDF 解析](scripts/support_pdf.py)

## 多轮评测

客服评测覆盖 **12 组、36 轮**商家对话。使用同一组问题对比检索策略，关闭上文后 Recall@4 为 48.08%，保留上文后为 **90.38%**。

| 指标 | 结果 | 统计范围 |
|---|---:|---|
| Recall@4 | **90.38%** | 26 轮检索中，前四条结果覆盖目标出处的平均比例 |
| 严格追问成功率 | **91.67%** | 12 次依赖上文的追问中，11 次满足回答与引用要求 |
| Pipeline Success Rate | **88.89%** | 36 轮中有 32 轮完成回答或按业务边界正确停止 |

[Qwen3 4B 逐轮记录](evals/results/dialogues.json) · [对话与标注](evals/dialogues.py) · [消融对照](docs/evaluation/dialogues.md) · [审核与证据评测](docs/evaluation/local.md) · [评测架构图](docs/architecture/eval-flow.svg)

<details>
<summary>运行资料与代码目录</summary>

[本地工作台](docs/setup.md) · [Pi 与 Ollama](docs/local-pi.md) · [React 前端](frontend/src/) · [后端服务](backend/app/) · [评测集](evals/)

</details>
