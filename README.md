# 棱审 · 商品合规审核 Agent

商家提交可充电桌面灯的申报、包装、附签和证明页。平台按 B001 3.0、3.1 分别审核。审核员可以查看每次取证、回到原图、处理申诉和补件，商家能在原申报中收到反馈。

[打开公开工作台](https://tommie-04.github.io/b001-audit-agent/) · [本机启动](#本机启动) · [本地评测](docs/evaluation/local.md) · [客服多轮评测](docs/evaluation/dialogues.md) · [数据库](docs/database.md) · [Pi 与 Ollama](docs/local-pi.md)

[![商家申报工作台](docs/media/merchant-portal.png)](https://tommie-04.github.io/b001-audit-agent/)

GitHub Pages 从 main 构建，展示已保存的示例、证据示意、执行回放与公开集评测。实际上传、模型调用、人工处理和客服需要本机服务。示例规则和材料来自练习资料包，仅用于教学。

## 一份材料如何产生两种决定

以包装最长边 90 mm、型号与证明相符的桌面灯为例。3.0 在小于 100 mm 时允许连接清晰的固定附签，3.1 在达到 80 mm 时要求使用外包装标签。

| 已知事实 | B001 3.0 | B001 3.1 |
| --- | --- | --- |
| 已确认使用附签，连接清晰，其余条件满足 | 通过 | 驳回，命中 B001.2 |
| 只能识别出附签，无法确认连接 | 待人工复核 | 驳回，命中 B001.2 |

公开示例回放采用第一组已核验事实。本地 PaddleOCR 读取该样例时走第二行。图上的文字、位置和置信度能帮助定位标签，物理连接由审核员看图确认。

## 系统如何运行

1. **商家申报**　React 接受 PNG、JPEG、PDF，单文件最多 10 MiB，一单最多 8 页。JPEG 转 PNG，PDF 由后端 PDFium 逐页渲染。可框选识别并确认预填内容，审核使用整页。
2. **保存与调度**　FastAPI 将图片写入 RustFS，将申报、材料摘要和每个版本的运行写入 PostgreSQL。Outbox 经 Redis Streams 投递给 Worker，先检查市场、品类和供电方式。明确不适用和适用信息不足的申报可直接结束。
3. **单 Agent 取证**　Pi Agent Core 通过本机 Ollama 调用 Qwen3 4B。模型从当前可用操作里选择下一步，Pi 经 MCP 检索条款、列本单材料、逐页读图。工具端检查工作区、运行、执行尝试与材料归属，调用预算为 max(8, 页数 + 4)，提前结束最多提醒两次。失败任务保留记录，可单独重跑。
4. **OCR 与核验**　Linux CPU 容器运行 PaddleOCR。Python 结合字段锚点、行间距和对齐关系区分同页多个标签。Worker 验证覆盖范围，按冻结规则交叉核验型号、材料编号、载体、有效期等。证据不清时保留原文与位置，交由人工复核。
5. **反馈与追溯**　PostgreSQL 保存事实、证据、事件和人工决定。SSE 向 React 推送进度与通知。商家查看理由和补件要求，管理员可核对模型轮次、调用结果、耗时、故障与原图。
6. **知识库与客服**　BGE-small-zh-v1.5 编码中文审核条款，multilingual-e5-small 编码英文商家政策，两者使用本地 ONNX。Qdrant 按版本摘要过滤审核条款，BM25 和稠密检索各取 20 个候选，RRF 融合后取前 4。客服支持历史追问、引用和转人工。尺寸问题按命中条款与规则阈值计算，通用政策由本地 Qwen 回答，引用无效时展示原文。

## 本机启动

已验证 Apple Silicon、8 GB 内存、Docker Desktop、Ollama、Node.js 24、uv 与 Python 3.12。将资料包解压到本机，根目录应含 01_规则包 和 03_公开开发集。首次准备需要网络下载依赖与模型。在一个终端保持 Ollama 运行，已有服务时可直接使用。

```bash
OLLAMA_NO_CLOUD=1 OLLAMA_NUM_PARALLEL=1 OLLAMA_CONTEXT_LENGTH=8192 OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 ollama serve
```

在项目根目录启动。首次脚本安装依赖、校验本地嵌入模型、准备 qwen3:4b、构建 OCR 镜像并启动工作台。OCR 权重可提前放到 services/ocr 下的 det.tar 和 rec.tar，构建时核对 [SHA-256](services/ocr/weights.py)。

```bash
export PACK="$HOME/Downloads/O2_AI商品审核官_资料包"
bash scripts/start_local_ocr.sh "$PACK"
```

打开 [本地工作台](http://127.0.0.1:5173/)。空库首次启动会生成两家商店和一位审核员，凭据仅保存在本机 `local-data/portal-accounts.txt`。服务重启后重新登录。默认配置用于回环地址演示，请勿将示例凭据用于公网服务。

模型、依赖、镜像及索引准备好后，后续启动可复用本机文件。若已有前端占用 5173，去掉 AUDIT_WORKBENCH=1 只启动后台。

```bash
docker compose up -d --no-build --wait
AUDIT_WORKBENCH=1 bash scripts/start_pilot.sh "$HOME/Downloads/O2_AI商品审核官_资料包"
```

### 试用

- 商家登录后新建申报，上传包装和证明，选中两个规则版本。可在「我的申报」查看进度与结果。管理员从「人工复核」查看证据，提交补件要求后切回商家查看通知。
- 客服可直接问「90 mm 的包装按 3.1 还能用附签吗？」未指定版本时先澄清。B001 基于资料包。美国站政策查询另需本地网页快照，和 B001 分库管理。
- 需要从零准备美国站政策时，在已安装 Chrome 的电脑上联网执行以下命令。网页结构变化可能影响采集，可先检查 local-data/support/articles 下的正文。完成后使用本地索引和模型，查询时无需联网，点击外部出处除外。

```bash
set -a
source .env.example
set +a
export PYTHONPATH=backend
CHROME_CHANNEL=chrome node scripts/support_sources.cjs
backend/.venv/bin/python -m app.support.index
```

可选的 [PDF 入库脚本](scripts/support_pdf.py) 用 pdfplumber 提取正文和表格，空白文本页渲染后交给同一 OCR 服务。安装 pdfplumber、reportlab 后可用 scripts/check_support_pdf.py 检查三条路径。

## 实测与复现

管理员打开「评测中心」，切换 Agent、OCR、RAG，按版本或偏差筛选，并导出 JSON 或 Markdown。详见[运行命令、指标和逐例说明](docs/evaluation/local.md)。

| 同一批公开开发集 | 首次审核结论与适用性均正确 | 工具成功 | 实际取证页的可读文本及定位 |
| --- | --- | --- | --- |
| Pi + 本机 Qwen3 4B | 15/20 | 72/72 | 104/104 |
| 固定调度 | 15/20 | 72/72 | 104/104 |

两组复用同一批 PaddleOCR 文本框。5 个偏差全部转复核，3 个涉及附签连接，2 个涉及能否确认型号缺失。40 条审核查询的混合检索 Recall@4 为 90.00%，MRR@4 为 0.956。客服章节命中和引用回归单独计分。当前指标只覆盖练习样例。

[商家客服多轮回归](docs/evaluation/dialogues.md)使用 12 组三轮合成对话。26 轮检索的混合 Recall@4 为 90.38%，关闭上一问和版本后为 48.08%。按需重试配置下，客服单轮通过 32/36，整组通过 9/12。直接带上文检索一次取得相同召回率，工作台默认使用该策略。

```bash
backend/.venv/bin/pytest backend/tests/unit evals/tests -q
npm test --prefix services/pi-runtime
npm test --prefix frontend
npm run build --prefix frontend -- --base ./
npm run test:browser --prefix frontend
```

浏览器测试需要 Playwright Chromium，或通过 PLAYWRIGHT_CHROMIUM_EXECUTABLE 指定本机 Chrome 路径。
