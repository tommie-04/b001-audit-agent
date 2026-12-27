# 本机启动

已验证 Apple Silicon、8 GB 内存、Docker Desktop、Ollama、Node.js 24、uv 与 Python 3.12。将资料包解压到本机，根目录应含 01_规则包 和 03_公开开发集。首次准备需要网络下载依赖与模型。在一个终端保持 Ollama 运行，已有服务时可直接使用。

```bash
OLLAMA_NO_CLOUD=1 OLLAMA_NUM_PARALLEL=1 OLLAMA_CONTEXT_LENGTH=8192 OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 ollama serve
```

在项目根目录启动。首次脚本安装依赖、校验本地嵌入模型、准备 qwen3:4b、构建 OCR 镜像并启动工作台。OCR 权重可提前放到 services/ocr 下的 det.tar 和 rec.tar，构建时核对 [SHA-256](../services/ocr/weights.py)。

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

可选的 [PDF 入库脚本](../scripts/support_pdf.py) 用 pdfplumber 提取正文和表格，空白文本页渲染后交给同一 OCR 服务。安装 pdfplumber、reportlab 后可用 scripts/check_support_pdf.py 检查三条路径。
