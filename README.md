# 商品合规审核 Agent

面向平台运营的多模态审核项目。Pi 负责查条款和调用取证工具，Python 按任务指定的 B001 版本核验申报、包装标签、附签和证明文件。审核结果可以追到规则摘要、源图页码及区域，并通过 SSE 回放工具调用。

```mermaid
flowchart LR
  C["CLI / React（后续）"] <-->|"申报、原图、结果、SSE"| API["FastAPI"]
  API -->|"审核运行 + Outbox"| PG[("PostgreSQL")]
  API -->|"原图"| S3[("S3 · RustFS")]
  PG -->|"Outbox 投递"| R[("Redis Streams")]
  R --> W["Python Worker"]
  W <-->|"取证请求 / 工具事件"| PI["Pi Agent Core"]
  PI -->|"MCP 只读工具"| M["Python MCP Server"]
  M -->|"版本过滤 · BM25 / Dense / RRF"| Q[("Qdrant")]
  M -->|"授权读图"| S3
  M -->|"结构化取证"| V["视觉适配器"]
  W -->|"冻结版本与同单证据"| B["Python · B001 规则"]
  B -->|"结果、证据、事件"| PG
```

## 90 mm 双版本演示

同一份申报与两页源图，分别提交两个 B001 版本。

| 规则版本 | 标签载体阈值 | 结果 |
| --- | --- | --- |
| 3.0 | 严格小于 100 mm 时允许固定附签 | `pass / applicable` |
| 3.1 | 严格小于 80 mm 时允许固定附签 | `reject / applicable` |

本地 **scripted** 验收使用真实的 FastAPI、PostgreSQL、Redis、RustFS、Pi 工具循环、MCP 和 Qdrant。图像提取由按原图 SHA256 匹配的固定观测驱动，稠密分支使用固定散列向量。判定、工具权限、检索过滤、事件记录均走应用代码。这个结果衡量服务链路，模型识图与语义检索效果需要 live 模式的实测。

## 在本机复现

需要 Python 3.12、uv、Node.js 24 和 Docker Compose。将题包保存在本机，导入脚本读取公开示例 9 原图与规则。仓库只提交代码及用于 scripted 测试的手工观测。

```bash
uv sync --project backend --python 3.12 --locked
npm --prefix services/pi-runtime ci
docker compose up -d --wait
bash scripts/start_pilot.sh "/path/to/O2_AI商品审核官_资料包"
```

另开终端运行演示。每次为报告指定一个新目录。

```bash
set -a
source .env.example
set +a
uv run --project backend --locked python scripts/demo_90mm.py \
  --bundle "/path/to/O2_AI商品审核官_资料包" \
  --mode scripted --out runs/90mm-scripted
```

报告保存两个运行的结果、证据和工具事件。切换到 live 模式时，在本机复制 `.env.example` 为 `.env`，设置 `AUDIT_MODEL_MODE=live`，填写 Pi 的 OpenAI Responses 模型、视觉 Chat Completions 服务和 embedding 服务，然后以 `AUDIT_ENV_FILE=.env` 启动。使用 `--mode live` 运行演示。真实模型的输出另存于独立目录。

## 测试与目录

```bash
uv run --project backend --locked pytest backend/tests/unit -q
npm --prefix services/pi-runtime test
```

运行 API、检索和 MCP 集成测试时，先启动服务、加载 `.env.example`，再设置 `AUDIT_TEST_BASE_URL=http://127.0.0.1:8000` 和指向本地题包的 `AUDIT_TEST_BUNDLE`，执行 `uv run --project backend --locked pytest backend/tests -q`。本阶段支持已确定的单标签、单证明取证路径。B001 的完整冲突规则、正式检索基准与 React 在后续任务交付。

- `backend/app/` 存放契约、规则、服务、检索与 MCP 实现。
- `services/pi-runtime/` 存放 Pi 的工具循环与 MCP 客户端。
- `evals/fixtures/` 存放可复现案例的手工观测；实测输出写到本机 `runs/`。
- [设计文档](docs/superpowers/specs/2026-12-11-b001-audit-design.md) 与 [实施计划](docs/superpowers/plans/2026-12-11-b001-audit-implementation.md) 记录完整交付范围。
