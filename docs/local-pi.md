# Apple Silicon 本地 Pi 模型

此配置用 MLX 在本机运行 Qwen2.5-1.5B-Instruct 4-bit。Pi 通过 OpenAI Chat Completions 读取真实模型的工具调用，Python MCP 用本地 BGE 检索和 Apple Vision OCR 取证。每次未完成的调用链最多接受两次待办提示，沿用原来的调用预算和 120 秒期限。页面代号由本单已授权的材料清单生成，保存的证据使用原材料 ID 和页码。

从仓库根目录安装 MLX 和模型。模型权重为 869 MB，固定修订版，首次下载后可离线推理。默认监听回环地址。

```bash
mkdir -p local-data
uv venv --python 3.12 local-data/mlx-runtime
uv pip install --python local-data/mlx-runtime/bin/python mlx-lm==0.31.3 mlx==0.32.5
local-data/mlx-runtime/bin/hf download mlx-community/Qwen2.5-1.5B-Instruct-4bit \
  --revision 8b403126fc14f14cfc99bb4cfa72ecbc129ea677 --local-dir local-data/qwen
HF_HUB_OFFLINE=1 local-data/mlx-runtime/bin/mlx_lm.server \
  --model "$PWD/local-data/qwen" --host 127.0.0.1 --port 8189 --temp 0 --max-tokens 512
```

在另一个终端将 `bundle` 指向题包根目录。启动器会下载并验证 BGE、编译 OCR、启动数据库和项目服务。

```bash
bundle=/path/to/student-bundle
cp .env.example local-data/qwen.env
cat >> local-data/qwen.env <<'ENV'
AUDIT_MODEL_MODE=live
PI_API=openai-completions
PI_MODEL=default_model
PI_BASE_URL=http://127.0.0.1:8189/v1
PI_API_KEY=local-development
AUDIT_VISION_MODE=ocr
AUDIT_EMBEDDING_MODE=local
ENV
AUDIT_ENV_FILE=local-data/qwen.env bash scripts/start_local_ocr.sh "$bundle"
```

在第三个终端运行双版本案例并保存逐次调用和证据。MLX 的本地接口接受示例配置中的占位 key。

```bash
set -a
source local-data/qwen.env
set +a
backend/.venv/bin/python scripts/demo_90mm.py --bundle /path/to/student-bundle \
  --mode live --out "runs/qwen-demo-$(date +%s)"
```

## 实测

在 Apple M2、8 GB 上，从同一份 90 mm 申报和两张原图创建两次独立运行。B001 3.0 得到 `pass / all_checks_satisfied`，耗时 11.54 秒；3.1 得到 `reject / carrier_not_allowed`，耗时 11.20 秒。两次模型各成功发出四个工具调用：一次查规则、一次列材料、两次读取原图。BGE 在各自版本都把 B001.2 排第一。该测量从 worker 领取隔离队列任务开始，到保存运行结果并读取 trace 为止，使用真实 Pi、MCP、Qdrant 和本地 OCR。最初直接向 1.5B 模型提供原始材料 ID 时，两版都在取图时返回 `scope_forbidden`；最终使用短页标识并明确检索问题。两次运行验证的是同一个双版本案例。

随后经标准 FastAPI、Outbox、Redis Streams 与 Worker 路径独立运行了全部 20 个公开单元，联合正确 20/20。两单由适用性预检直接结束，其他 18 单进入 Pi 取证。全批按所有可读参考字段计，源页、文字、IoU 同时合格 104/116。浏览器双版本验收与本批的一部分共享一个本地 worker，报告里的整单耗时包含排队和轮询。[逐单工具记录与评估](../evals/results/full-stack-live.json)
