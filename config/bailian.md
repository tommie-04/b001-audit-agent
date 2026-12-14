# 百炼北京 · 服务端配置与启动

`config/bailian.env.example` 是可在仓库根目录加载的 Bash 配置片段，不是前端环境文件。它不含凭据；默认 **scripted + 本地 OCR + 本地 BGE**，不会发送模型请求。沿用已有 Python/Node 依赖、PostgreSQL、Redis、RustFS、Qdrant、规则资料包、OCR 二进制及 BGE 模型目录。没有新依赖和新迁移。

## 单页取证与本地调试

百炼 `qwen4-max` 关闭思考时，单页取证请求使用[严格 JSON Schema](https://help.aliyun.com/zh/model-studio/qwen-structured-output)。包装和证明文件各有五种允许的字段。模型响应仍经过服务端校验，异常时记录失败原因，禁止自动改用 OCR。Trace 的配置摘要包含响应格式。

本地调试可在启动 `scripts/start_pilot.sh` 前设置 `AUDIT_DEV_RELOAD=1`。API 监听 `backend/app`，MCP 监听 `backend/app/tools` 下的 Python 修改。运行审核时请避免修改工具代码。Worker、Pi Runtime 和环境变量变更需重新启动服务。

## 配置

在仓库外准备权限仅限当前用户的服务配置文件，作为 `AUDIT_ENV_FILE`。文件依次加载已有本地基础服务配置和模型模板，例如：

```bash
source "$HOME/.config/lens/local-services.sh"  # 已有本地数据库、存储、API 和运行签名配置
source config/bailian.env.example
# 在此之后覆盖开关；不把密钥写入模板、命令、VITE_*、浏览器或版本库。
```

上述路径为占位。也可在隔离开发环境中使用 `.env.example` 作为基础并覆盖目标服务地址。已有脚本会先升级目标数据库并索引规则，启动前核对本地数据库、桶和队列。不要指向生产环境。服务端通过安全环境注入 `DASHSCOPE_API_KEY`；非空 `PI_API_KEY`、`VISION_API_KEY` 分别优先于共享值。基础配置若重置专用变量，请在其后注入专用值。非百炼 provider 不继承共享值。不要将密钥粘贴到启动命令中。

| 场景 | AUDIT_MODEL_MODE | AUDIT_VISION_MODE | AUDIT_ALLOW_IMAGE_EGRESS |
| --- | --- | --- | --- |
| 默认离线 | scripted | ocr | 0 |
| 仅在线调度（可能计费），本地识图 | live | ocr | 0 |
| 仅在线识图（可能计费、传图） | scripted | live | 1 |
| 在线调度与识图（可能计费、传图） | live | live | 1 |

在线模式仅在获得模型费用及对应材料传输授权后手动启用。图片开关是服务端全局开关，影响新启动的普通案件和示例；如不允许图片离开机器，始终设为 0。固定观测 `AUDIT_VISION_MODE=scripted` 仅用于内置示例。没有自动付费切换、模型降级或线上失败后的本地结果替代。Pi 调度模型只接收取证任务、规则与页面代号等工具上下文，VLM 单独接收原图。评测中的视觉入口也受外发开关限制。

- 北京 `https://dashscope.aliyuncs.com/compatible-mode/v1`，LLM `PI_PROVIDER=bailian` / `PI_API=openai-completions` / `PI_MODEL=qwen4-35b-a3b`，VLM `VISION_PROVIDER=bailian` / `VISION_MODEL=qwen4-max`。百炼适配只接受北京地址或测试回环地址。旧 OpenAI-compatible Chat Completions 使用各自 `*_PROVIDER=openai-compatible`、`*_BASE_URL`、`*_MODEL`、专用密钥和 `PI_API=openai-completions`。原 OpenAI Responses 使用 `PI_API=openai-responses`、`PI_PROVIDER=openai` 及 Pi 内置模型。非回环地址使用 HTTPS。
- 两端分别配置 `*_TEMPERATURE`、`*_MAX_TOKENS`、`*_MAX_RETRIES`（0–2，默认 0）。`PI_TIMEOUT_MS` 单位毫秒，`VISION_TIMEOUT_SECONDS` 单位秒；保留整轮取证 120 秒、单工具 30 秒上限，视觉请求含重试共享最多 28 秒。只对同一模型的暂时不可用或超时在允许范围内重试；LLM 已开始返回流后不重发。拒绝、限流、额度或鉴权错误直接失败。每次实际重发可能单独计费。
- 百炼 `PI_ENABLE_THINKING=0`、`VISION_ENABLE_THINKING=0`，显式改为 1 才发送开启思考参数。思考、工具与 JSON 模式的组合是否被账号及模型支持须以实际服务为准；不兼容不重选模型。`AUDIT_EMBEDDING_MODE=local`，使用已有本地 BGE。

## 启动

从仓库根目录，先启动已有本地基础服务，在第一个终端执行（替换示例路径）：

```bash
AUDIT_ENV_FILE="$HOME/.config/lens/pilot.sh" bash scripts/start_pilot.sh "$PACK"
```

在不带模型密钥的第二个终端执行：

```bash
curl -fsS http://127.0.0.1:8000/health
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

健康检查只反映运行模式，不代表供应商连通或账号具备额度。不开启外发也能在 `http://127.0.0.1:5173/` 走上传、双版本审核、证据和历史回放。调整配置后重启整组服务；旧 OCR 任务不能在新配置下自动外发。历史案件只读恢复不触发模型。更换视觉配置后若旧任务报 `image_egress_disabled` 或 `vision_profile_changed`，核对配置及授权，不要自动重提。

`GET /api/runs/{run_id}/trace` 使用现有工作台鉴权。查看 `model_started`/`model_finished`、`vlm_finished`、`vision_finished` 以及 `summary.llm`、`summary.vlm`。`model`/`vision_model` 是请求型号，`response_model` 仅取供应商实际返回值；`retry_count` 从 0 开始。usage 取供应商上报，缺失为 null，任一请求缺失时不推算总体消耗。没有线上验证或成本估算。
