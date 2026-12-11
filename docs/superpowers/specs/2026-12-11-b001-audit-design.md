# 商品合规审核 Agent 设计

状态为待审阅。首个交付是 B001 90 mm 双版本的真实端到端案例。终版覆盖 B001 3.0 / 3.1 的完整判定、证据复核与反馈迭代。R001–R060 可检索，执行接口只开放 B001 两版。目标是 GitHub 作品和可复现的本地评测，题包的正式赛制、隐藏集和评分独立于本项目。

## 1. 产品与架构

运营人员导入商品申报、包装图和证明文件，选择规则版本开始审核。在工作台查看结论、适用性、决定性事实、条款及原图区域。并排比较同一材料在两个版本下的结果，或回放一次补证过程。

下图是 GitHub 首页的架构图草案。交付时将源保存到 `docs/architecture/overview.mmd`，导出为 `docs/architecture/overview.svg`，在根 `README.md` 项目简介下方嵌入 SVG。图后依次放 90 mm 演示、本地启动、实测指标和目录入口。

```mermaid
flowchart LR
    UI["React 审核工作台"] <-->|"提交、结果、SSE 回放"| API["Python · FastAPI"]
    API -->|"案件、运行、Outbox"| PG[("PostgreSQL")]
    API -->|"上传 / 有效期内读取"| S3[("S3 兼容对象存储")]
    PG -->|"待投递任务"| PUB["Python · Outbox 投递器"]
    PUB -->|"XADD"| REDIS[("Redis Streams")]
    REDIS -->|"消费 / 恢复待确认任务"| WORKER["Python · 审核 Worker"]
    WORKER -->|"运行上下文"| PI["Node.js · Pi Agent Core"]
    PI -->|"三个只读工具 · MCP"| MCP["Python · MCP Server"]
    MCP -->|"版本过滤 + BM25 / 向量 / RRF"| Q[("Qdrant")]
    MCP -->|"审核材料与工具凭据"| PG
    MCP -->|"读取授权原图"| S3
    MCP -->|"图像结构化提取"| MODEL["视觉模型"]
    PI -->|"返回证据引用及工具事件"| WORKER
    WORKER -->|"版本化事实核验"| POLICY["Python · B001 规则引擎"]
    POLICY -->|"判定与可追溯理由"| WORKER
    WORKER -->|"结果、checkpoint、事件"| PG
    PG -->|"按事件序号读取"| API
```

| 组件 | 持有的数据与职责 |
|---|---|
| FastAPI / Worker | FastAPI 创建案件、物料快照和审核运行。Worker 管理运行阶段，调用 Pi，校验取证结果，执行 B001 判定并保存结果。API 与 Worker 调用同一规则代码。 |
| Pi | 独立 TypeScript 进程，使用 Pi Agent Core，按单建立会话。三个自定义工具委托给 MCP。模型选择下一步收集的证据及是否补看材料，返回已取得的 evidence ID。 |
| MCP / 视觉模型 | Python MCP Server 提供 `search_rules(query, limit)`、`list_materials()`、`inspect_material(material_id, focus)`。视觉输出包含事实及原图位置，经服务端校验后生成 evidence ID。 |
| Qdrant | 存公开条款文本、稀疏与稠密表示、来源版本和文档摘要。按版本限定两路召回，RRF 融合，返回原文引用。 |
| PostgreSQL / 对象存储 | PostgreSQL 持久化案件、物料索引、授权证据、运行、规则产物、Outbox、阶段 checkpoint 与事件。原图字节存 S3 兼容对象存储并记录 SHA256。 |
| Redis Streams / React | Redis Streams 负责异步调度和待确认消息恢复。React 查看案件、执行进度、条款和证据，按运行事件序号恢复 SSE。 |

参考接口文档。[Pi Agent Core](https://github.com/earendil-works/pi/tree/main/packages/agent) · [MCP SDK](https://modelcontextprotocol.io/docs/sdk) · [Qdrant Hybrid Queries](https://qdrant.tech/documentation/search/hybrid-queries/) · [Redis XAUTOCLAIM](https://redis.io/docs/latest/commands/xautoclaim/)

## 2. 四份业务契约

- **AuditInput。** `case_id`、`run_id`、`rule_id`、`rule_version`、`policy_sha256`、`review_date`、商品申报和材料快照。材料具有 `material_id`、角色、源页、对象摘要。API 生成运行及版本摘要并固化输入。90 mm 切换版本时，两次运行引用同一个案件和相同的物料摘要。
- **Fact。** `kind`、`subject_id`、`value`、`state`（`known`、`missing`、`unreadable`）、`evidence_ids`。同一标签内的字段共享 subject ID，附签连接是独立事实。完整且清晰的检查区域才支持 `missing`。申报尺寸、日期和适用条件直接来自输入。
- **Evidence。** `evidence_id`、`run_id`、`material_id`、`page_index`、可选归一化 `bbox`、`observation`。区域不可可靠定位时允许源页引用。写入前验证材料属于该单、页码有效及矩形有序。Pi 返回证据 ID，由 Worker 读取经校验的取证批次；模型自行拼出的 ID 无法取得证据权限。指定版本的规则引用使用 `clause_id` 及 `source_sha256`。
- **AuditResult。** `run_id`、`rule_id`、`rule_version`、`policy_sha256`、`execution_status`、`label`、`applicability`、`reason_code`、原因、决定性条款和证据、`trace_id`。业务标签是 `pass / reject / ambiguous`；执行故障使用 `execution_status=error`、`label=null` 和具体错误码。规则的适用性单独评估。

显式版本总是由任务选择。B001 先检查适用性，再考虑有效材料冲突和例外，然后处理明确不满足与影响结论的未知。版本 3.0 / 3.1 分别以严格小于 100 / 80 mm 接受固定且连接明确的附签。源自申报的尺寸、证书字段、附签连接和实际页码各自保留来源。RAG 可帮助 Pi 查找条款、理解取证范围和补证，形成本次判定的检查项从冻结的可执行策略加载。

## 3. 服务边界、权限与恢复

- 外部 API 为 `POST /api/cases`（multipart，申报 JSON 与 PNG）、`POST /api/cases/{case_id}/runs`（版本和 `Idempotency-Key`）、`GET /api/runs/{run_id}`（状态与结果）、`GET /api/runs/{run_id}/events`（SSE，按 `Last-Event-ID` 续读）、`GET /api/runs/{run_id}/materials/{material_id}`（授权读取）。本地演示使用单一工作区的访问凭证。资源查询绑定工作区，业务工具的授权进一步缩到当前运行。React 通过带鉴权头的 fetch 读取 SSE。
- Pi 内部入口 `POST /internal/runs/{run_id}/collect` 流式返回规范化 NDJSON 工具事件与最终 evidence ID。Worker 给 Pi 短期运行令牌，服务端从令牌解析运行及 attempt，指令和材料文本都作为数据处理。Pi 工具表只注册上述三个工具，模型端无 shell、任意文件、任意 URL 或数据库凭据。MCP 每次查询授权；超预算、越权、模型错误、可读性不明分别留痕。默认每次运行 120 秒，单工具 30 秒，最多 8 次外部工具调用，可在部署配置中调整并记录。
- 采用运行表、Outbox、事件表与证据表。API 在同一事务写入运行、首条事件和 Outbox；投递器锁定待投递行，向 `audit.runs` 执行 XADD，再标记已投递。投递重试可能产生重复消息，运行唯一键与 Worker 的数据库租约保护终态。消费者组 `audit-workers` 使用 XREADGROUP，恢复时用 XAUTOCLAIM；重领后先检查 PostgreSQL 运行租约，确认租约过期或运行已结束再继续。运行租约更新独立于模型调用，通过单调递增的 attempt epoch 拒绝迟到尝试的写入。结果与终态事件同事务提交，随后 XACK。
- PostgreSQL 保存 `queued → collecting → evidence_ready → completed/error` 的业务状态。已提交的 `evidence_ready` 可以直接恢复规则判定。之前中断则用同一输入和版本重新取证，模型调用可能重试，已提交的终态仅保留一次。SSE 只发送可公开的业务事件，按 `(run_id, seq)` 重放，日志避开密钥及未过滤的模型上下文。

## 4. 90 mm 首个验收案例

用题包公开示例 9 导入一个案件。来源任务 ID 为 `u463143f504a9b3bb8fb5fb712fd216b5`。导入脚本按材料角色从输入 JSONL 找出包装和证书两页，保持图像字节、源页与申报原值。该任务申报市场 Q、可充电桌面灯、型号 `EDU-753`、最长边 90 mm、审核日 2029-07-12。证书编号和附签编号均是 `QLAB-753826`，证书截止日当天包含在有效期内。

| 运行 | 预期结论 | 验收证据 |
|---|---|---|
| 同案，B001 3.0 | `pass / applicable` | 检查使用 100 mm 阈值，可见的连接关系和标签字段来自包装图，编号与有效期来自证明文件。 |
| 同案，B001 3.1 | `reject / applicable`，`carrier_not_allowed` | 检查使用 80 mm 阈值，决定性原因是 90 mm 的包装须使用外包装标签，原图的标签载体是固定附签。 |

第一阶段验收须能用标准 CLI 命令安装依赖、运行服务、导入一单并取得两结果。CI 模式注入固定的模型响应，通过真实 FastAPI、队列、Pi 工具循环、MCP 和存储，允许重现输出。模型模式对同一批原图调用真实视觉模型和 Pi 模型，必须留下实际工具事件、证据和规则摘要。两套运行分别标记和保存。首轮覆盖该案例所需的已知事实分支，后续补全多标签、作废、冲突、不可读及未提交等分支。首轮碰到超出已支持的事实组合须显式报告 `pilot_scope_unsupported`。

## 5. 评测和发布

| 评测 | 数据、方法与输出 |
|---|---|
| 检索 | 手写 40 条中文查询并冻结 gold 条款 ID。覆盖精确词、改写、版本近似条款及一般条款。相同查询、版本过滤、索引快照和 k，对比 BM25、Dense、RRF，报告 Recall@4、MRR@4、逐例排名及错版本命中数。单 gold 查询的 Recall@4 等于命中率。 |
| 延迟 | 本机预热后循环 40 条查询 20 轮，随机种子固定、单并发。两路共同计时从进入检索到返回结果，含分词、查询向量生成、数据库往返与融合。记录样本数、P50/P95、失败、机器配置和模型版本。另报不含 embedding 的查询耗时，标注测量范围。 |
| 审核 | 用 20 个公开 B001 单元做可复现开发评测，另冻结独立自建留出集，覆盖边界、视觉扰动、已知不满足与冲突。视觉模型直接出结论作为基线，和 Pi + 规则引擎使用同样的输入及同一视觉模型版本，保存各自调用预算与逐例输出。报告标签与适用性联合正确率、按版本指标、缺失/非法/执行错误，以及对照组全对率。 |
| 证据 | 题包公开标注样例用于协议检查。自建 gold 对字段、状态、材料、源页及区域执行联合核验，用 IoU ≥ 0.5 判断区域匹配。保留错页、框偏移和语义不支持诊断，逐条报告可核查的例子。 |
| 工程与迭代 | 12 项验收覆盖访问控制、工具失败、队列恢复及 SSE。冻结 baseline 产物摘要，记录每条反馈和规则依据，重新跑公开集与保护集；保护集新增错误为零、反馈准确率不降且无新增执行错误方可激活候选。报告成功项数与失败明细。 |

基线、候选、Git SHA、数据集摘要、工具与模型版本、seed 和结果明细一起写入独立运行目录。简历和 README 只使用真实模型模式对应的测量结果，并写明样本量及环境。资料包作为本地导入源，GitHub 自带案例用自主生成且可发布的等价样例。参考答案仅供评测进程读取，运行时和知识库使用材料与规则。设计与实施计划将放入新目录 `b001-audit-agent/`，作为后续独立仓库根。
