# 本机取证循环

[准备依赖和启动工作台](../README.md#本机启动) 后，访问 http://127.0.0.1:5173/health 应返回 model_mode 为 live、vision_mode 为 ocr、embedding_mode 为 local。live 在此表示真实调用本机模型。基础设施和业务服务均使用回环地址。

| 组件 | 实测配置 | 责任 |
| --- | --- | --- |
| Ollama | qwen3:4b，127.0.0.1:11434，单并发，8K 上下文 | 选择工具、生成客服答案 |
| Pi Agent Core | Node.js，127.0.0.1:8001 | 执行取证循环，跟踪预算与页面覆盖，记录调用 |
| Python MCP | Streamable HTTP，127.0.0.1:8002/mcp | 校验运行与材料归属，执行检索、列页、逐页检查 |
| OCR | Linux ARM64 CPU，127.0.0.1:58080 | PaddlePaddle 3.2.2、PaddleOCR 3.3.2、PP-OCRv5_mobile 检测与识别 |
| Worker 与 FastAPI | Python 3.12，API 端口 8000 | 规则预检、持久化、启动 Pi、判定、人工复核和通知 |

## 取证过程

[Worker](../backend/app/worker.py) 先按冻结的规则检查申报。进入取证时，[Pi](../services/pi-runtime/src/agent.ts) 向模型传递当前版本、剩余工具、已授权的未读页代号和预算。工具结果被压缩成任务状态。页面里的任意指令和图片均不进入调度模型。

[适配器](../services/pi-runtime/src/model-request.ts) 调用 Ollama 原生 /api/chat，关闭思考输出，温度为 0，每轮最多输出 128 tokens。用 JSON Schema 约束 action、query、page，程序再次核对动作和页代号，生成调用标识并转换为 Pi 的 toolCall 事件。Pi 驱动工具调用，实际取证由 [MCP 服务](../backend/app/tools/mcp_server.py) 完成。固定策略由独立的 scripted provider 提供，只用于显式对照测试。

- search_rules 只检索绑定版本，list_materials 返回本单材料。inspect_material 只能使用已列出的页。已完成操作从下一轮候选中移除。
- 每轮 Ollama 请求默认上限 45 秒。单次 MCP 调用上限 30 秒，Pi 运行截止时间 120 秒，Worker 租约 140 秒。CPU 负载或页数过多可能导致任务超时。失败进入异常队列，重新执行保留上一次记录。
- 工具预算为 max(8, 页数 + 4)。提前结束且仍有待办时最多提醒两次。程序验证条款、所有页和证据覆盖后再交给规则引擎。

## 从文字到证据

[OCR 服务](../services/ocr/server.py) 接受 PNG，返回文字、置信度和归一化坐标。长边超过 1440 像素时先等比例缩小。原图单独保留。[字段提取](../backend/app/tools/ocr.py) 按材料角色读取型号、材料编号、覆盖型号、有效起止日期等，使用行高、纵向距离、左边界和重复字段分组。同页多列分别保留，跨页也不会共用同一标签身份。低于 0.90 的识别结果保留原文及位置，字段标为待确认。该阈值用于本轮保守筛选，尚未做独立置信度校准。

附签和外包装可通过材料类别、明确标题或练习资料的标准版式区分。OCR 无法可靠证明连接线存在，也无法凭空白识别结果断言标签缺项。管理员可在「材料与证据」查看原图，在「Agent 日志」查看模型和工具事件。历史运行的模型字段仅用于回放。

## 本机检查

```bash
ollama show qwen3:4b
docker compose ps
curl -fsS http://127.0.0.1:58080/health
curl -fsS http://127.0.0.1:5173/health
```

已在应用侧限制 Python、Pi 和测试页面到本机地址，使用公开样本完成双版本取证、人工要求补件、商家历史回查和两类客服问答。测试没有关闭操作系统网络。准备依赖、采集公开政策、打开外部链接及 GitHub 同步需要网络。
