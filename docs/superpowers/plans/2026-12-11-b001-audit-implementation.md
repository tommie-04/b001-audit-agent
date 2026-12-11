# B001 商品审核 Agent 实施计划

> 使用 Superpowers executing-plans 按任务执行。当前为文档审阅阶段，用户确认后从任务 1 开始。每项通过验收后单独提交代码。

**目标**　先用同一份 90 mm 原始材料，经真实服务链路跑出 B001 3.0 通过与 3.1 驳回，再补齐 B001、保护回归与 React 展示。

**设计**　[商品合规审核 Agent 设计](../specs/2026-12-11-b001-audit-design.md)

**技术栈**　Python 3.12、FastAPI、Pydantic、SQLAlchemy + Alembic、Node.js 24、TypeScript、Pi Agent Core、MCP SDK、PostgreSQL 16、Redis 7、Qdrant、S3 兼容存储、React + TypeScript、Docker Compose。任务 2 锁定运行依赖和镜像版本，选定可执行 BM25 与 Dense 混合查询的 Qdrant 版本。

## 文件落点

以下均相对未来仓库根 `b001-audit-agent/`。当前仅有两份规划文件。

```text
README.md                                    启动、演示、架构图与实测结果
compose.yaml                                 本地运行拓扑
.env.example                                 模型、时限、对象存储的配置键
backend/
  pyproject.toml                             Python 应用及测试入口
  migrations/                                PostgreSQL schema 和演进
  app/
    contracts.py                             输入、事实、证据、结论
    api.py                                   提交、状态、材料与 SSE
    persistence.py                           事务、运行租约、Outbox 与事件
    storage.py                               对象读取、写入及摘要
    dispatch.py                              Outbox 发布至 Redis
    worker.py                                工作队列、Pi 调用、判定与恢复
    pi_client.py                             内部 NDJSON 客户端
    rules/b001.py                            规则谓词与决策顺序
    rules/registry.py                        规则产物加载与摘要
    retrieval/index.py                       条款导入与索引快照
    retrieval/search.py                      检索、过滤与融合
    tools/mcp_server.py                      MCP 工具注册和任务授权
    tools/vision.py                          视觉适配器、状态及区域校验
  tests/
    unit/test_b001.py
    integration/test_runs.py
    integration/test_mcp.py
    integration/test_retrieval.py
    integration/test_recovery.py
services/pi-runtime/
  package.json                               Pi、MCP 客户端依赖与锁定入口
  src/agent.ts                               Pi 会话与工具适配
  src/server.ts                              NDJSON 事件流入口
  src/scripted.ts                            仅 CI 使用的模型流
  test/agent.test.ts
frontend/
  src/api.ts                                 请求、鉴权与 SSE 续读
  src/App.tsx                                审核和版本对比工作台
  src/EvidenceViewer.tsx                     原图与证据区域
  e2e/audit.spec.ts
scripts/
  demo_90mm.py                               导入、提交、等待和断言
evals/
  retrieval.py                               检索质量及延迟
  audit.py                                   基线与候选对照
  evidence.py                                值、页码及区域联合评测
  compare.py                                 版本回归与激活门槛
  fixtures/                                  自建案例和冻结的评测清单
docs/
  architecture/overview.mmd                  README 图源
  architecture/overview.svg                  README 嵌图
  superpowers/                               已确认的设计与计划
```

## 第一步 · 一份材料跑两个版本

端到端对照固定为公开示例 9 的原图和元数据，只替换审核版本。最终输出须包含同一案件 ID、同一物料摘要、独立运行 ID、指定规则版本与 SHA、实际取证事件和证据引用。CI 的 scripted 模型和真实模型各跑一次，输出目录独立。所有命令在实现后从仓库根执行，模型凭证由用户通过本地环境配置。

### 任务 1 · 定义契约并锁住 90 mm 规则边界

文件为 `backend/app/contracts.py`、`backend/app/rules/b001.py`、`backend/app/rules/registry.py`、`backend/tests/unit/test_b001.py`。

- [ ] 用四份契约实现 Pydantic 类型。将 `evaluate_b001(audit_input: AuditInput, facts: Sequence[Fact], evidence: Sequence[Evidence], policy: B001Policy) -> AuditResult` 作为规则入口。先写以下参数化断言，`input_fixture` 和 `facts_fixture` 从独立手工创建的已读事实构造。每组以规则版本及实际产物 SHA 构造输入。
- [ ] 验证阈值严格小于、结束日包含当天、型号和材料编号匹配、字段同标签、连接关系独立。策略文件从本地规则包导入并记录源摘要，两版各有唯一产物 SHA。在这个阶段，输入满足案例的单标签、单证明、事实可确认条件即可执行；其余合法但尚未支持的组合返回 `pilot_scope_unsupported`。
- [ ] 用 `uv run --project backend pytest backend/tests/unit/test_b001.py -q` 收敛。通过后提交规则契约和测试。

```python
@pytest.mark.parametrize(
    ("size_mm", "version", "label"),
    [(90, "3.0", "pass"), (90, "3.1", "reject"),
     (80, "3.0", "pass"), (80, "3.1", "reject"),
     (100, "3.0", "reject"), (100, "3.1", "reject")],
)
def test_attached_tag_threshold(size_mm, version, label, audit_fixture):
    audit_input, facts, evidence, policy = audit_fixture(size_mm, version)
    result = evaluate_b001(audit_input, facts, evidence, policy)
    assert (result.label, result.applicability) == (label, "applicable")
    assert result.policy_sha256 == policy.sha256
    if label == "reject":
        assert result.reason_code == "carrier_not_allowed"
```

### 任务 2 · 从 API 上传材料并调度一个可追踪运行

文件为 `compose.yaml`、`.env.example`、`backend/pyproject.toml`、`backend/migrations/`、`backend/app/{api,persistence,storage,dispatch,worker}.py`、`backend/tests/integration/test_runs.py`。

- [ ] 先写集成断言。创建一个案件并上传两页，核对源页和对象摘要。两次以相同 `Idempotency-Key` 提交同案同版只返回一个 run ID。相同 key 但版本不同返回 409。用新 key 提交另一版本，返回独立 run ID 和不同策略摘要。
- [ ] 用 Docker Compose 启动 PostgreSQL、Redis、Qdrant 与 S3 兼容存储。迁移创建 `cases`、`materials`、`policy_artifacts`、`audit_runs`、`outbox`、`run_events`、`evidence`。唯一键包含工作区和幂等键、`(run_id, seq)` 及 `(run_id, attempt_epoch, tool_call_id, item_no)`。
- [ ] 编写 `POST /api/cases`、`POST /api/cases/{case_id}/runs`、`GET /api/runs/{run_id}`。Outbox 投递器发布 `run_id` 到 `audit.runs`。消费者组 `audit-workers` 从队列取出运行并写 `collecting` 事件。集成测试使用测试取证器完成任务，并验证终态提交在 XACK 前。
- [ ] 跑 `uv run --project backend pytest backend/tests/integration/test_runs.py -q`。验收同案两版、幂等键和运行状态后提交。

### 任务 3 · 接通 Pi、MCP 和版本限定的 Hybrid RAG

文件为 `backend/app/retrieval/{index,search}.py`、`backend/app/tools/{mcp_server,vision}.py`、`backend/app/pi_client.py`、`services/pi-runtime/{package.json,src/agent.ts,src/server.ts,src/scripted.ts,test/agent.test.ts}`、`backend/tests/integration/{test_mcp,test_retrieval}.py`。

- [ ] 先写三类失败断言。同一个阈值查询在 3.0 只能取到相应版本的 100 mm 条款，3.1 只能取到 80 mm 刊本；另一个案件的 material ID 被 MCP 拒绝；Pi 只可返回真实工具产生且属于该次尝试的 evidence ID。测试覆盖 `scope_forbidden`、`tool_timeout`、`invalid_evidence`。
- [ ] 导入两版 B001、总则和补充说明，按条款保存原文、版本、`clause_id`、来源 SHA。先做版本及语料范围过滤，再给 BM25 和 Dense 各取 20 条，RRF 取 4。中文词法分析保留型号、规则编号和 `QLAB-` 等带符号锚点。测试读取真实 Qdrant 并同时检查命中项与其版本。
- [ ] 用 MCP Python SDK 实现三个工具，以任务令牌解析 `run_id`、`attempt_epoch` 和物料范围。工具读取 S3 原图调用视觉适配器，校验字段类型和坐标，落库后返回证据 ID。使用 Pi SDK 自定义工具代理给 MCP；将 Pi 事件映射为 `tool_started`、`tool_finished`、`evidence_ready` 或 `run_error`，给 Worker 提供 NDJSON。绝对运行截止时间会向下游传播。运行失败与可继续的单工具不确定分别处理，按已取证事实及规则推导。
- [ ] 用 Pi 可注入的模型流给 CI 一个固定工具调用序列，再通过同一套 Pi 调用路径配置真实模型。配置中记录 `PI_MODEL`、`VISION_MODEL`、`EMBEDDING_MODEL` 及对应端点，支持分别替换。真实 Pi 模型须支持工具调用，视觉端须能返回结构化文本和图像区域，embedding 端须能检索中文。首次真实评测固化实际配置。执行 `npm --prefix services/pi-runtime test` 和 `uv run --project backend pytest backend/tests/integration/test_mcp.py backend/tests/integration/test_retrieval.py -q`，验证版本隔离与权限测试后提交。

### 任务 4 · 双版本演示及第一阶段验收

文件为 `scripts/demo_90mm.py`、`backend/app/{worker,api}.py`、`backend/tests/integration/test_runs.py`、`README.md`。

- [ ] 编写脚本读取题包的示例 9 输入行，只用其公开输入与对应两张图创建案件。明确按任务的材料角色读取，校验源页，并保存上传前后的 SHA。20 个单元的参考输出由后续评测脚本单独读取。
- [ ] 提交同一案件的 3.0 / 3.1，轮询并保存 `comparison.json` 与两条事件轨迹。断言执行均为 `completed`，适用性均为 `applicable`，标签依次为 `pass`、`reject`，3.1 的原因码为 `carrier_not_allowed`。核对两版引用的阈值分别为 100 mm 和 80 mm，证据至少定位到正确物料与源页。证据含区域时验证有序及源图坐标。
- [ ] 实现只读事件接口和按 `Last-Event-ID` 续读。断言每条运行都有实际 Pi 工具开始和结束事件、规则产物摘要及可回查的证据，输出摘要不含凭证。
- [ ] 分别用 scripted 和 live 模式验收。scripted 模式仍使用真实 Redis、数据库、对象存储、Qdrant、Pi 循环和 MCP。live 模式使用真实 Pi 模型和图片提取，保留原始失败及诊断，不以固定回复替代。
- [ ] 在 README 记录两种模式及启停步骤。只有 live 模式也达到预期，才标记「90 mm 真实链路完成」。通过后提交，并保存独立的两份报告。

```bash
AUDIT_MODEL_MODE=scripted docker compose up -d --build
uv run --project backend python scripts/demo_90mm.py \
  --bundle "./local-data/O2_AI商品审核官_资料包" \
  --base-url http://localhost:8000 --mode scripted --out runs/90mm-scripted

AUDIT_MODEL_MODE=live docker compose up -d --build
uv run --project backend python scripts/demo_90mm.py \
  --bundle "./local-data/O2_AI商品审核官_资料包" \
  --base-url http://localhost:8000 --mode live --out runs/90mm-live
```

两种模式共用同一份 Compose 服务定义，`AUDIT_MODEL_MODE` 传入 API、Worker、Pi 和图像工具进程。脚本先检查 API 报告的模型模式与 `--mode` 一致。模型凭证只配置在负责调用的进程。A/B 两个版本在每次验收中保持相同的模型与参数。

## 后续任务 · 从可演示到可评测

### 任务 5 · B001 全语义及可复现评测

- [ ] 在 `backend/app/rules/b001.py` 补齐适用性短路、多标签、同号证书期限冲突、作废、未提交、不可读、编号和日期边界。测试日期非法和闭区间端点，测试「明确不满足 + 其他证据未知」，以及特别冲突优先的组合。
- [ ] 在 `backend/app/retrieval/index.py` 导入 R001–R060 到检索语料。写请求测试验证执行接口拒绝未支持的规则，而检索验收能在允许范围内读取其条款。
- [ ] 建立 `evals/{retrieval,audit,evidence}.py` 与输入清单。40 条检索题逐条预标 gold，输出三种召回的 Recall@4、MRR@4，再跑 800 次预热后的串行延迟采样。对公开 B001 20 单及自建留出集保存逐例基线/候选结果，并对标注核对值、状态、材料、源页和 IoU。
- [ ] 使用 `uv run --project backend python evals/audit.py --dataset public-b001 --out runs/b001-public` 复算摘要，核对完成、非法、缺失和错误之和等于冻结分母。只有独立真实模型运行才生成简历可引用的报告。

### 任务 6 · 恢复、故障与反馈回归

- [ ] 在 `backend/tests/integration/test_recovery.py` 冻结 12 项验收。访问控制三项为跨单物料、过期令牌、错阶段 epoch。工具失败三项为模型超时、调用超预算、非法证据。队列三项为重复投递、取证 checkpoint 后中断、结果提交后 XACK 前中断。SSE 三项为游标续读、终态后重连、跨工作区拒绝。
- [ ] 在 `backend/app/{persistence,worker,dispatch}.py` 落库恢复和 epoch 防迟写，加入真实 Redis 重领及 PostgreSQL 状态断言。回归中重复提交只留下一个有效终态，已进入 `evidence_ready` 的恢复不重新请求模型。
- [ ] 在 `evals/compare.py` 加版本对照与激活门槛，冻结 baseline 和候选摘要，记录反馈采纳理由及原文。故意引入一个保护集退化候选，验证激活被阻止，再跑一次允许激活或有依据的 no-change。

### 任务 7 · React 与 GitHub 首页交付

- [ ] 在 `frontend/src/{api.ts,App.tsx,EvidenceViewer.tsx}` 做案件入口、并排版本结果、原图证据定位与工具时间线。图上矩形使用归一化坐标映射到实际显示的图像边界。运行进度通过已提交事件的序号去重和补读。
- [ ] 在 `frontend/e2e/audit.spec.ts` 用真实服务的 scripted 模式验收。上传材料，选择两版，等待两个终态，点击 3.1 决定性证据跳到包装原图，核对页码和框位置，刷新后保留事件历史。
- [ ] 把设计图与实际服务接口逐边核对，产出 `docs/architecture/overview.mmd` 和 `overview.svg`，在根 README 简介下嵌图。提供启动、双版本示例、演示、目录和评测复现命令。在干净环境走一轮快速启动，确认 README 数字与真实报告一致。
