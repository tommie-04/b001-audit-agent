# 棱审 · 商品合规审核 Agent

**同一份 90 mm 桌面灯申报，为什么换一个规则版本就被驳回？** 棱审面向平台运营，把申报、包装、附签与证明交给可回查的审核流程。Pi 负责取证，Python 按指定规则判定。复核人员可以并排看两个版本，点击证据回到原图，再回放每次工具调用。

[打开在线工作台](https://tommie-04.github.io/b001-audit-agent/) · [本地启动指南](#本地工作台自主上传) · [简历版本](docs/resume.md) · [代码与面试讲解](docs/interview.md) · [开发迭代记录](docs/iterations.md)

[![棱审商家中心，右上角可切换管理员](docs/media/merchant-portal.png)](https://tommie-04.github.io/b001-audit-agent/)

在线工作台由 GitHub Actions 从 `main` 构建并发布到 GitHub Pages。首次打开进入商家中心，点击「示例案件」查看申报结果。右上角切换「管理员登录」可核对证据示意、回放 Agent 日志和查看双模型评测快照。要上传自己的图片或 PDF，请先启动本机服务，再从「本地运行指南」打开本地工作台。

公开示例使用合成商品、证书与规则。可执行审核覆盖 **B001 3.0 / 3.1**，**R001–R060** 的全文进入进阶知识检索库。

## 从一份材料到两个决定

| 固定附签，其他条件满足 | B001 3.0 | B001 3.1 |
|---|---|---|
| 80 mm | 通过 | 驳回 |
| **90 mm** | **通过** | **驳回** |
| 100 mm | 驳回 | 驳回 |

尺寸取自申报。3.0 允许最长边严格小于 100 mm 的商品使用可确认固定的附签，3.1 将阈值改为 80 mm。90 mm 示例复用同一 case 和材料 SHA，两次 run 独立绑定规则 SHA。点击 3.1 卡片的“复核证据”，能看到决定性条款 B001.2 及包装源页。[双版本验收脚本](scripts/demo_90mm.py)

### 1 · 业务链路

![从申报、绑定版本、异步投递到规则判定和回放](docs/architecture/audit-flow.svg)

FastAPI 把 PNG 存入兼容 S3 的 RustFS，在 PostgreSQL 中保存材料摘要。启动审核时运行记录与 Outbox 在同一事务内完成，Dispatcher 投递 Redis Streams。Worker 持有本次 attempt 的租约，完成判定后先提交数据库再确认队列消息。事件按 run 内序号持久化，React 用 Last-Event-ID 续读。[异步 Worker](backend/app/worker.py) · [数据库事务](backend/app/persistence.py)

### 2 · 取证循环

![Pi 在受控工具与观察之间循环，证据达到条件后交还 Python](docs/architecture/agent-loop.svg)

Pi 每轮收到上轮工具结果，可查条款、列材料或检查某页。宿主限制工具、预算和超时；Python MCP 校验 run、attempt、租约、材料及页码。字段保留来源和可读状态，同单补证能调整下一页的检查顺序。Worker 复核证据是否覆盖输入页，再执行同标签、编号、证明有效期和冲突规则。明确不适用或适用性未知的单子可以在预检结束。[Pi 循环](services/pi-runtime/src/agent.ts) · [MCP 工具](backend/app/tools/mcp_server.py) · [B001 判定](backend/app/rules/b001.py)

在 Apple Silicon 上也可用 MLX 运行 Qwen2.5-1.5B-Instruct 4-bit。通过正式 API 提交同一份 90 mm 材料，两版各执行一次查规则、一次列材料和两次原图取证，得到预期的通过与驳回。模型只看到本单页标识，Python 保存原材料 ID 与页码。[本机真实模型复现](docs/local-pi.md) · [逐次调用与规则排名](evals/results/live-90mm.json)

### 3 · 如何评测

![检索、审核结论、证据定位三个独立评测分母](docs/architecture/eval-flow.svg)

| 验收对象 | 实测结果 | 如何核对 |
|---|---|---|
| Hybrid RAG | 40 条冻结查询。BM25 / BGE / RRF 的 Recall@4 分别为 **87.92% / 89.58% / 90.00%**，RRF MRR@4 **0.9563**。三路错版本命中均为 0 | [题目、口径与排名](evals/retrieval/README.md) |
| 本机检索延迟 | Apple M2、8 GB，Qdrant 1.16.2，预热 40 次、单并发 800 次。包含查询编码，P50 **6.69 ms**、P95 **8.38 ms** | [800 次原始采样](evals/retrieval/measured/latency.csv) |
| B001 双模型回归 | Qwen4-35B-A3B 调度、Qwen4-Max 取证、Python 规则判定。公开开发集 10 个场景 × 2 个版本。调整载体识别提示后，联合正确数从 **15/20** 变为 **20/20**。复测文本及定位 **104/116**，共 151,843 tokens | [逐例报告](docs/evaluation/b001-live.md) · [评分脚本](evals/live_report.py) |
| B001 公开审核（本地 OCR） | 10 个案例 × 两个版本。在相同 20 单上，整页 OCR → 版面关系 → 完整性 → 区域重读，联合正确数为 **11 → 16 → 18 → 20**。最终 **116/116** 个可读字段同材料、同页、文本匹配且 IoU ≥ 0.5 | [逐例评测和标注](docs/evaluation/b001-visual.md) |
| 全服务路径 | **20/20** 公开单元联合正确，按全部参考字段计 **104/116** 定位合格。两单由申报直接判定不适用，省去 12 个参考字段的读图。本机 Qwen 真实 tool calling 和可重复工具策略分别运行全部 20 单，均得到上述结果。结论和证据插件分进程运行 | [真实 Qwen 逐单报告](evals/results/full-stack-live.json) · [可重复策略](evals/results/full-stack.json) |
| 新合成布局 | 12 个自绘场景、两版共 **24 单**，先冻结预期再测。整页 OCR **15/24**，候选 **24/24**。公开保护集 **16/16** 保持正确，注入一次退化后阻止激活 | [留出集生成器](evals/holdout.py) · [逐例记录](evals/results/b001-visual.json) |
| 工程回归 | **12/12** 个权限、租约、重投及 SSE 场景通过。另有工具重放、同页取证与超时分类测试 | [故障矩阵](backend/tests/integration/test_resilience.py) · [Pi 测试](services/pi-runtime/test) |

公开案例用于开发回归，留出集由项目自建。竞赛隐藏集和真实商家照片的准确率未知。供应商超时等执行错误与材料本身的“不确定”分别记录。

在线与本地工作台的「评测快照」均读取随版本发布的脱敏报告，可按规则版本或未命中项筛选。每个规则版本使用各自的官方图片。同图切换版本另作功能验收。文本命中要求同材料、同页、NFKC 规范化后完全一致，定位还要求 IoU ≥ 0.5。耗时按运行计，分位数取最近秩。

命令行脚本通过 `POST /api/auth/login` 获取对应角色的 JWT 后，用它设置 `AUDIT_API_TOKEN`，上传使用商家身份，读取 Trace 使用管理员身份。在已配置管理员令牌的后端环境中，使用现有公开样本运行 ID 离线核分。脚本只读本机 API 和公开资料，不调用模型。它按版本、申报、日期、有序材料角色、页码与 SHA-256 匹配公开输入，拒绝重复单元，随后读取参考答案。执行错误计入分母。

```bash
backend/.venv/bin/python evals/live_report.py --bundle "$AUDIT_TEST_BUNDLE" "$RUN_ID_30" "$RUN_ID_31"
```

## 审核追踪与视觉取证

工作台用同一条运行记录串联工具调用、图像取证、证据检查点和规则判定。历史案件可以按版本回放并跳转原图。工作台按店铺、商品和提交时间展示申报，执行时间线显示工具操作、字段可读性、判定理由与中文条款名称。管理员下载的 JSON 保留排查所需的运行标识。通过 `GET /api/runs/{run_id}/trace?download=true` 导出脱敏事件，按 `seq` 排序，按 `attempt` 区分重试。

[百炼配置](config/bailian.md)支持分别指定调度模型和视觉模型。默认关闭图片外发。百炼 Qwen4-Max 在非思考模式下按包装、证明文件分别使用严格 JSON Schema 提取单页证据。服务端再校验字段类型、原文与证据框。视觉模型提取字段，Python 按冻结版本判定。同一标签同时出现外包装载体和附签已连接两条矛盾证据时，B001.2 标记为需要复核。若另有明确违规，仍按违规处理。视觉响应格式不合规时，Trace 记录校验原因和可用的字段位置，不写入模型原文。

包装图和证明页分别使用独立的字段清单。标签型号使用 `label_model`，证书覆盖型号使用 `covered_models`。兼容旧响应时，只有在同一主体缺少标签型号、型号原文有明确标识、型号和材料编号的区域中心都位于载体框内时，才会将 `product_model` 识别为标签型号。证据不足时保留待复核状态。历史记录不会自动改写。

## 本地工作台（自主上传）

本地依赖、服务配置和数据库就绪后，设置 `AUDIT_WORKBENCH=1` 可在同一终端启动前端和后端。前端只接收后端地址、PATH 与 HOME。默认访问 http://127.0.0.1:5173/ ，退出脚本会停止本次拉起的进程。可用 `AUDIT_UI_PORT` 自定义端口。模型设置见[百炼配置](config/bailian.md)。

```bash
AUDIT_WORKBENCH=1 AUDIT_ENV_FILE="$HOME/.config/lens/pilot.sh" bash scripts/start_pilot.sh "$HOME/Downloads/O2_AI商品审核官_资料包"
```

### 商家中心与审核中心

本地工作台首次启动时创建两家店铺（`merchant`、`merchant2`）和管理员（`admin`）。随机密码仅写入本机 `local-data/portal-accounts.txt`。使用不同浏览器窗口分别登录商家和管理员即可体验协作。登录令牌有效期 8 小时，默认重启 API 后重新登录。GitHub Pages 提供静态演示。

- **商家**可以上传图片或 PDF，查看本店申报与复核决定。机器驳回后可申诉或修改重报。收到补件要求后重新提交材料，新案件关联原运行。
- **管理员**在人工复核中处理待核验案件与商家申诉，填写理由，选择通过、驳回或补件。审核记录、异常任务、Agent 日志、商家咨询和商家管理分开查看。异常任务支持新建运行重试。
- **客服**支持关联本店申报、在线留言、回复、追问和结单。消息与人工决定写入 PostgreSQL，SSE 通知接收方刷新。点击通知可打开对应的案件或咨询。
- **数据**采用 [15 张业务表](docs/database.md)。JWT 绑定登录账号，后端校验角色与店铺归属。旧案件保留在管理员视图，未归属的旧队列任务不会自动执行。

macOS 已准备好 Python、Pi、前端依赖、本机 BGE 权重和 Swift OCR 时，可直接复用以下启动方式（不安装依赖）。首次准备见下文 `start_local_ocr.sh`。使用示例环境，仅绑定本机。启动脚本先执行 Alembic 增量迁移，再索引并启动各服务。

```bash
export PACK="$HOME/Downloads/O2_AI商品审核官_资料包"
export AUDIT_VISION_MODE=ocr AUDIT_OCR_BIN="$PWD/local-data/bin/vision"
export AUDIT_EMBEDDING_MODE=local AUDIT_EMBEDDING_DIR="$PWD/local-data/bge-small-zh-v1.5"
docker compose up -d --wait
bash scripts/start_pilot.sh "$PACK"
```

第二个终端（同样在仓库根目录）：

```bash
curl -fsS http://127.0.0.1:8000/health
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

打开 http://127.0.0.1:5173/ 。`scripted + ocr + local` 表示固定工具策略、真实本机识图、本机 BGE，不是模型自主调度。选择对应角色并登录。首页选择新建案件；示例案件是独立的静态记录，点击运行才会生成新的示例案件。

- macOS 启动脚本在有 Swift 工具链时编译本地 PDF 渲染器。上传未加密 PDF（单文件最多 10 MiB、8 页）可逐页预览，同文件共享材料类型。系统保存转换后的 PNG 和页码，原 PDF 不入库。其他环境可用 `AUDIT_PDF_BIN` 指定兼容程序。
- 在线视觉模式可从整页或拖选区域提取申报建议。点击识别才向配置的视觉模型发送所选内容。确认后只填空白项，包装尺寸与审核日期由用户核实。建议不作为证据，提交审核会重新读取完整页面。B001 的适用范围为 Q 市场可充电桌面灯。
- 用合成图片填写申报（例如 Q、桌面灯、可充电、90 mm），选择包装、附签或证明页，确认预览和源页码，选择一个或两个版本提交。每页 10 MiB、最长边 8192 像素、最多 1600 万像素，共 1–8 页。JPEG 在浏览器按方向转成 PNG，摘要与证据对应提交的 PNG。普通上传需启用本机 OCR 或显式授权并配置在线视觉取证。预检不适用或适用性未知可能不调用 OCR。
- 在运行记录查看工具、耗时及回放，复核证据查看原图与区域。启动失败在当前页按版本重试，复用幂等键；执行失败后主动重新审核会新建一次运行。历史入口只读，不重启任务。
- 新浏览器重新登录，从历史申报按店铺、品类、型号与时间辨认记录。可用 `GET /api/cases?page=1&size=10`、`GET /api/cases/{case_id}` 核对运行 ID。重启应用后再次查验。旧案件创建时间未知，排在新案件之后。保留 Compose 命名卷，不要用 `down -v` 清理。
- 本地 OCR 全栈浏览器测试在 `frontend` 运行 `npm run test:browser`，需要可用的 Playwright Chromium，或设置 `PLAYWRIGHT_CHROMIUM_EXECUTABLE` 指向本机 Chrome。测试会写入合成案件，请使用隔离的测试库、队列和对象桶。

### 商家规则咨询

在商家中心打开「咨询客服」即可直接提问。自动检索根据问题关键词和上一轮的版本选择政策库，B001 未指定版本时默认查询 3.1。也可以手动限定范围或选取申报记录。点击引用编号展开原文。切换范围或点击「新对话」开始新的会话，右上角「聊天历史」可恢复当前账号的规则对话和人工工单。公开 Pages 提供本地工作台入口和浏览器工单，知识库请求仅在本地工作台执行。

- **B001 练习规则**支持无订单查询。选择 3.1，输入「B001.2 对附签有什么要求？」，展开引用核对 80 毫米。切换到 3.0 重问，条款阈值为 100 毫米。明确指定的条款编号优先按版本查找，其他条款按相同策略摘要检索。

- **我的申报**按当前工作区读取已完成的审核记录，按版本和策略摘要核对 B001，优先显示命中条款，再检索补充说明。服务端校验申报归属。
- **TikTok Shop 美国站**收录电子产品、类目资质、商品发布、限售品、危险品、商品质量六篇公开政策。按标题分段，长段按换行、句末和 650 字符上限切分，保留来源、章节、采集日期、内容摘要和父段或相邻片段。Qdrant 使用独立集合和别名，BM25 词项索引与 multilingual-e5-small 向量各召回最多 20 条，RRF 融合后返回最多 4 条原文。该库只供咨询，不参与 B001 判定。

在仓库根目录执行，需已安装前后端依赖、本地 Chrome 并启动 Qdrant。政策与模型只保存在本机。网站内容更新后可重新采集和构建。

```bash
export PYTHONPATH=backend AUDIT_QDRANT_URL=http://127.0.0.1:56333
uv pip install --python backend/.venv/bin/python -r backend/app/retrieval/requirements-local.txt
backend/.venv/bin/python scripts/support_model.py
CHROME_CHANNEL=chrome node scripts/support_sources.cjs && backend/.venv/bin/python -m app.support.index
backend/.venv/bin/python evals/support.py
```

可选 PDF 导入脚本 [support_pdf.py](scripts/support_pdf.py) 接收本地 PDF 路径、标题和美国站原文 URL，依赖 pdfplumber。按页读取文本与有边框表格，无文本和表格时调用本地 Vision OCR。导入后重新建索引。合成双页样本检查见 [check_support_pdf.py](scripts/check_support_pdf.py)，另需 ReportLab 和本地 Vision 可执行文件。

具备本地 BGE 模型、资料包和已建库环境时，可用 `bash scripts/start_support.sh "$HOME/Downloads/O2_AI商品审核官_资料包"` 单独启动查询演示（不启动审核 Worker，请勿在该模式提交新审核）。运行完整工作台时无需额外启动此脚本。选择 TikTok Shop 美国站，询问「电子产品经销商的进货发票要提供哪些信息？」，追问「多久以内开具的才可以？」，核对 Electronic Products Requirements 中的 Purchase Invoice 章节。

默认使用本地检索。部分常见主题在对应原文包含所需内容时提供预编中文要点，其余展示候选原文。后端显式配置 `SUPPORT_LLM=bailian` 和 `DASHSCOPE_API_KEY` 可启用中文解读，默认模型为 `qwen4-35b-a3b`。问题、上轮问题、结论摘要及引用片段会发送到百炼。调用失败或引用序号无效时退回原文。

#### 客服检索评测

[对照脚本](evals/support_benchmark.py) 在六篇网页上固定 E5、词典、BM25、RRF 与 Top 4，比较子块长度。按文档 ID 和章节判定命中。每次独立建评测索引，不切换工作台别名。原文上下文用 E5 分词器计数，未计入提示词或回答，不作为百炼账单用量。

| 子块上限（字符） | 片段数 | 开发集 Hit@4 | MRR@4 | 平均上下文 Token |
|---|---:|---:|---:|---:|
| 320 | 255 | 18/20 | 0.7875 | 660.0 |
| 650 | 136 | 20/20 | 0.8875 | 768.1 |
| 960 | 105 | 20/20 | 0.8875 | 829.6 |

按命中数、MRR、较少上下文依次选取 650 字符。在同一批网页另选 12 个不同目标章节测试，带词典扩展的 BM25、纯 E5、混合检索分别命中 2/12、12/12、12/12，MRR@4 为 0.1111、0.7153、0.7153。网页内容与采集日期可能变化。[逐题记录](evals/results/support.json) 保存语料摘要、问题、目标和排名。该小样本仅评估目标章节召回。

在仓库根目录复测，需 Qdrant 和两个已构建的本地索引。第二项 [离线回答检查](evals/support_answers.py) 覆盖摘要关键词、来源、版本和范围提示，12/12 通过。百炼生成质量、语义忠实度未计入。

```bash
export PYTHONPATH=backend AUDIT_QDRANT_URL=http://127.0.0.1:56333
export AUDIT_RULE_DIR="$HOME/Downloads/O2_AI商品审核官_资料包/01_规则包"
export AUDIT_EMBEDDING_MODE=local AUDIT_EMBEDDING_DIR="$PWD/local-data/bge-small-zh-v1.5"
backend/.venv/bin/python evals/support_benchmark.py
backend/.venv/bin/python evals/support_answers.py
```

## 本地运行（准备依赖与示例）

需要 Python 3.12、uv、Node.js 24、Docker Compose 和解压后的学生资料包。以下命令在仓库根目录执行。只看交互可直接打开在线展示或启动 frontend。

~~~bash
export PACK="$HOME/Downloads/O2_AI商品审核官_资料包"
uv sync --project backend --python 3.12 --locked
npm ci --prefix services/pi-runtime
npm ci --prefix frontend
docker compose up -d --wait
bash scripts/start_pilot.sh "$PACK"
~~~

另开终端启动界面，打开 Vite 输出的地址，点击“运行 90 mm 示例”。默认本地配置加载两页按原图 SHA 匹配的固定观测和散列向量，适合验证权限、事件和版本链路。测量识图与语义检索时使用下表的 OCR 和 BGE 配置。

~~~bash
npm --prefix frontend run dev
~~~

| 配置 | 作用 |
|---|---|
| AUDIT_MODEL_MODE=scripted 或 live | 控制 Pi 动作选择。scripted 经真实 Pi 和 MCP 执行可重复策略；live 使用模型 tool call。 |
| AUDIT_VISION_MODE=ocr、AUDIT_OCR_BIN | 使用本机 Apple Vision 程序提取文字、轮廓和坐标。macOS 编译命令见[视觉复现说明](docs/evaluation/b001-visual.md)。也支持配置在线视觉模型。 |
| AUDIT_EMBEDDING_MODE=local、AUDIT_EMBEDDING_DIR | 加载带校验和的 BGE-small-zh-v1.5 ONNX 权重，建索引与查询使用同一模型配置。[依赖和下载命令](evals/retrieval/README.md) |
| AUDIT_ENV_FILE=.env | 服务启动时加载指定文件。可从 .env.example 复制本地配置；示例凭证用于 loopback。 |

macOS 可直接运行下面的启动器，它会准备已锁定的依赖、校验模型权重并编译 Swift OCR。请先用 Ctrl+C 停止原服务，以便复用同一组端口。

~~~bash
bash scripts/start_local_ocr.sh "$PACK"
~~~

要复跑全服务公开审核，须使用上述本地 OCR 配置，在另一个终端运行下列命令。每次指定新输出目录。预测阶段只读取输入，评分插件随后读取公开参考。

~~~bash
export PACK="$HOME/Downloads/O2_AI商品审核官_资料包"
export AUDIT_API_TOKEN=audit-demo-local
PY=backend/.venv/bin/python
"$PY" scripts/demo_90mm.py --bundle "$PACK" --mode scripted --out runs/dual-01
"$PY" scripts/audit_public.py --bundle "$PACK" --out runs/public-01
"$PY" evals/evaluate.py --bundle "$PACK" \
  --inputs "$PACK/03_公开开发集/inputs/audit_inputs.jsonl" \
  --references "$PACK/03_公开开发集/references/audit_gold.jsonl" \
  --outputs runs/public-01/predictions.jsonl --out runs/public-01/plugins.json
~~~

### 目录导航

| 路径 | 去这里看什么 |
|---|---|
| [backend/app](backend/app) | FastAPI 上传与启动、PostgreSQL 事务、Redis 投递与恢复、SSE 和原图授权 |
| [backend/app/rules](backend/app/rules) · [contracts.py](backend/app/contracts.py) | 规则编译、版本摘要、证据与事实契约、三态判定 |
| [backend/app/retrieval](backend/app/retrieval) · [backend/app/tools](backend/app/tools) | 规则分段、BM25 / BGE 索引、Qdrant 过滤与 RRF、MCP 权限与 OCR |
| [services/pi-runtime/src](services/pi-runtime/src) | Pi Agent Core 的 provider、工具执行、短期任务记忆和截止时间 |
| [frontend/src](frontend/src) | 案件表单、双版本工作台、原图字段框和事件回放 |
| [evals](evals) · [scripts](scripts) | 三路检索、视觉消融、独立评估插件、留出集、回归门禁和整链演示 |
| [架构图](docs/architecture) · [Superpowers 设计与计划](docs/superpowers) | 三张架构图与最初设计决策 |

### 运行测试

在服务就绪后执行。检索集成测试与常驻 MCP 应使用相同的 embedding 配置。关闭服务时在启动终端按 Ctrl+C，然后运行 docker compose stop。

~~~bash
set -a
source .env.example
set +a
export AUDIT_TEST_BUNDLE="$PACK" AUDIT_RULE_DIR="$PACK/01_规则包"
export PORTAL_TEST=1
backend/.venv/bin/pytest backend/tests evals/tests -q
npm --prefix services/pi-runtime test
npm --prefix frontend test
(cd frontend && npx playwright install chromium && npm run test:browser)
~~~
