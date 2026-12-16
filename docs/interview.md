> 历史版本记录。当前使用 [Pi 与本地 OCR](local-pi.md)，最新结果请引用[本地评测](evaluation/local.md)。

# 用一单商品讲清项目

**面试开场（约 40 秒）**　平台运营想知道一盏桌面灯能不能上架，更要知道依据在哪。我把一次审核拆成取证和判定。Pi 在工具循环里查当前版本的条款、列本单材料、逐页取证。Python 从结构化事实核对同一张标签、证明编号和有效期。拿 90 mm 的同一份材料切版本，3.0 通过，3.1 驳回。面试官可以在工作台点击驳回理由、看到包装源页上的证据，再回放对应工具调用。

## 简历四条与代码

| 可用表述 | 先打开哪里 | 演示动作 |
|---|---|---|
| 基于 Pi Agent Core 和 MCP 构建审核取证循环，按任务与尝试次数隔离工具权限，记录调用预算、耗时和错误。12 项权限、恢复与回放用例全部通过。 | [Pi 工具循环](../services/pi-runtime/src/agent.ts)、[令牌与租约](../backend/app/scope.py)、[12 项用例](../backend/tests/integration/test_resilience.py) | 展开同一个 call ID 的开始与结束事件，再展示过期令牌及 stale writer 测试。 |
| 搭建按版本过滤的 BM25 + BGE 双路召回，Qdrant RRF 融合。40 条冻结查询上，Recall@4 达 90.0%，MRR@4 为 0.956；M2 本机 800 次单并发热检索 P95 为 8.38 ms。 | [稀疏向量与索引](../backend/app/retrieval/index.py)、[过滤与融合](../backend/app/retrieval/search.py)、[逐题排名](../evals/retrieval/measured/rankings.json) | 挑一道多 gold 题，指出前四名漏了哪条，再解释平均召回率。 |
| 实现包装、附签、证明的字段级取证与版本化规则判定。在 20 个公开 B001 单元上，整页 OCR 基线联合正确 11/20，引入版面、完整性与区域重读后达 20/20；逐页 OCR 评测中 116 个可读参考字段全部匹配到源页、文字及 IoU ≥ 0.5 的区域。 | [视觉提取](../backend/app/tools/ocr.py)、[原生 OCR](../backend/app/tools/native/vision.swift)、[规则引擎](../backend/app/rules/b001.py)、[证据评测](../evals/audit_plugins/evidence.py) | 切换规则版本，比较同一页不同结论；检查一处字段框，再解释判定“未知”的条件。 |
| 用 PostgreSQL 保存版本、证据、checkpoint 和事件，结合 Outbox、Redis Streams 与租约支持异步投递及故障恢复，在 React 通过 SSE 续读、回放与并排比对。 | [持久化](../backend/app/persistence.py)、[队列](../backend/app/dispatch.py)、[Worker](../backend/app/worker.py)、[React SSE 客户端](../frontend/src/client.js) | 演示取证完成后中断，恢复后仍引用同一条旧 evidence ID；刷新页面继续看记录。 |

## 为什么这是 Agent loop？workflow 在哪里？

以 90 mm 为例，每轮 Pi 将已有消息、任务及工具签名交给 provider。收到 tool call 后，harness 校验调用预算并经 MCP 执行，取得带来源的 **tool result**，把 observation 放回消息上下文。下一轮用刚读到的信息选动作，最后由宿主检查证据覆盖并停止。工具声明、执行和事件订阅都能在同一个 collect 函数中定位。[工具循环](../services/pi-runtime/src/agent.ts)

外层 workflow 的步骤由应用约束：创建 → 领取 → 适用性预检 → 取证 → checkpoint → 规则判定 → 终态。内层有哪些动作取决于 provider。可重复演示由 scripted provider 选择，一张标签读不清时，EvidenceMemory 会把同单附签排到前面；live provider 使用模型的 tool call。演示时说清用的哪种策略，能解释为什么相同输入可重复回归。[预检与业务判定](../backend/app/rules/b001.py) · [可重复策略](../services/pi-runtime/src/scripted.ts) · [记忆](../services/pi-runtime/src/memory.ts)

**Runtime harness 管什么？** 它负责给模型装配工具、传递本次 run 的身份、施加预算和截止时间、采集事件并验证返回结果。单次 MCP 调用配置 30 秒，整次 Pi 运行截止 120 秒；页数多时调用预算随页数增加，上限由上传页数约束。错误分类决定进入重试、恢复或执行错误分支。业务上的 ambiguous 留给证据确实不充分的情况。[预算](../services/pi-runtime/src/budget.ts) · [运行入口](../services/pi-runtime/src/server.ts) · [Python 适配](../backend/app/pi_client.py)

**为什么选 MCP？** Python 工具服务统一暴露 search_rules、list_materials、inspect_material，TypeScript 的 Pi 通过一个协议消费。案件边界由服务端执行，令牌绑定 run、attempt 和过期时间，数据库校验活动租约，按本单允许的 material_id 与 page_index 取图。页面内容是取证输入。切换客户端也必须经过同样的权限检查。[MCP 服务](../backend/app/tools/mcp_server.py)

**Memory 存什么？** 当前进程记录已看页面、事实状态、证据引用和待核实字段，供下一轮选页。较长期的案件状态保存在 PostgreSQL。重启能从 evidence_ready checkpoint 接续；若取证尚未完成，新尝试重新取证。不同运行保留各自的证据，系统没有跨商家的偏好记忆。[运行内记忆](../services/pi-runtime/src/memory.ts) · [数据库事务](../backend/app/persistence.py)

### 用一次真实调用定位源码

| 讲解顺序 | 代码位置 | 对照运行时看什么 |
|---|---|---|
| 1. Worker 把取证交给 Pi | [process](../backend/app/worker.py#L17) | 查版本和适用性，选择继续或从 checkpoint 恢复。 |
| 2. 模型先提出工具动作 | [agent.prompt](../services/pi-runtime/src/agent.ts#L163)、[工具适配器](../services/pi-runtime/src/agent.ts#L50) | 3.1 的第一次成功调用是 search_rules，返回首位为本版 B001.2。 |
| 3. 工具从本单原图提取证据 | [inspect_material](../backend/app/tools/mcp_server.py#L67) | list_materials 给出可访问页，两次 inspect_material 各返回一个可追踪的证据引用。 |
| 4. Harness 验收并停止 | [收集完成条件](../services/pi-runtime/src/agent.ts#L179)、[checkpoint](../backend/app/persistence.py#L185) | 模型发结束文本后仍校验必要工具和页覆盖。证据齐全后交给 Python。 |
| 5. 运营人员看到结论和时间线 | [事件订阅](../services/pi-runtime/src/agent.ts#L150)、[SSE 接口](../backend/app/api.py#L144) | 3.1 的 reason_code 为 carrier_not_allowed；3.0 用同一份材料得到 all_checks_satisfied。 |

把上面五行与[本机 Qwen 双版本逐次记录](../evals/results/live-90mm.json)并排读一次，就能把“Agent、工具、业务规则分别做了什么”讲清楚。

## 容易被追问的取舍

**为什么让 Python 作最终判断？** “包装最长边严格小于 80 mm”有精确边界，尺寸取申报值；视觉工具擅长读图、字段与位置。把二者分开，可以保持材料摘要不变，只替换冻结规则重跑，也能写 80、90、100 mm 的边界测试。3.0 对应 100 mm，3.1 对应 80 mm。等于阈值时必须在外包装上展示标签。[规则编译](../backend/app/rules/registry.py) · [边界测试](../backend/tests/unit/test_b001.py)

**两个标签冲突怎么办？** 字段由 subject_id 归到各自标签或证明上，同一对象内核对；保留所有有效可见对象。清晰作废的对象先排除，两张未作废标签的材料编号冲突会优先触发 ambiguous。能在清晰完整的范围确认字段缺失时判 reject，遮挡、不可读时保留证据缺口。[规则优先级](../backend/app/rules/b001.py)

**BM25 与向量为什么能融合？** BM25 看词项与语料频率，善于对准精确字段、编号和术语。BGE 用查询和文本的向量相似度处理改写。候选先限制在任务绑定版本，RRF 按名次倒数贡献合并，两支各取 20 个候选，再取前 4。模型 profile 区分向量空间，绑定的策略 SHA 区分语料版本。自建 40 条查询有 14 条为多相关条款，Recall@4 按每题 gold 被覆盖的比例平均，MRR@4 只看首个相关项。P95 的计时包含查询 embedding 和 Qdrant 本地往返。[评测口径与原始记录](../evals/retrieval/README.md)

**能叫 exactly-once 吗？** Redis 提供至少一次投递；Outbox 保证任务与待发送记录在同一事务，发布成功与标记 published 之间仍可能重复。Worker 由数据库原子领取，旧 attempt 的迟到写入会被拒绝；终态先提交再 XACK，重投遇到终态只确认消息。取证阶段可能重复消耗推理时间。恢复测试检查同一结果与证据引用。[恢复测试](../backend/tests/integration/test_resilience.py)

**SSE 怎么断线续读？** 服务端把序号与事件写在同一数据库事务。前端记住最后收到的 ID，带 Last-Event-ID 续读并按序去重，后端筛选 seq 大于游标的记录。SSE 传进度，上传和重新发起任务走普通 HTTP。详情里的源图请求同样带鉴权。[FastAPI 事件接口](../backend/app/api.py) · [浏览器验收](../frontend/tests/workbench.spec.js)

**如何回答“20/20 能推广吗”？** 20 个公开单元来自 10 个商品的双版本，调试时已经可见。它们衡量教学案例回归。另看独立布局留出集，以及真正隐藏评测。把检索、OCR、证据定位、规则和模型动作选择分别评估，才能判断新失败来自哪里；同一公开数据上的增益不能说明线上准确率。[审核评测](evaluation/b001-visual.md)

**两种典型故障如何诊断？** 查 tool_finished 的 ok、error_code、elapsed_ms，定位模型、工具超时或权限错误；再查 run 的 attempt 与 evidence_ready。若视觉工具已成功，比较截图上的原文、识别的 Fact 与规则 cited evidence_ids。线上复核还要区分“定位是否正确”和“这个事实是否足以支持结论”，当前自动证据插件主要量前者。[证据插件](../evals/audit_plugins/evidence.py) · [结论插件](../evals/audit_plugins/conclusion.py)

**为什么两份证据报告的数字不同？** 离线视觉评测要求读完每页，命中 116/116。业务工作流先判断适用性，两单直接结束；这两单包含 12 个可读参考字段。以全部参考字段为分母，工作流的观察覆盖为 104/116。这样能展示预检节省了哪些调用，也保留了可比的分母。[全服务报告](../evals/results/full-stack.json)

**为什么要给小模型短页标识？** 最早两次真实 Qwen 尝试都能检索和列材料，随后因为生成的长材料 ID 不匹配被 MCP 拒绝。现在先把本单经授权的列表映射为 p1、p2，仅允许模型从这个集合选页；宿主还原原 ID、页码和角色，再由 MCP 复核。若模型提前输出文本，宿主最多两次提示未完成事项，沿用原预算和截止时间。正式 API 的双版本轨迹各有四个成功工具调用。这是一个能从复现失败讲到设计取舍的 agent loop 例子。[页标识映射](../services/pi-runtime/src/page-handles.ts) · [实测轨迹](../evals/results/live-90mm.json)
