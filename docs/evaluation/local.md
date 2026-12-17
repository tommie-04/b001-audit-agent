# 本地审核与检索评测

[评测中心的内置报告](../../frontend/src/b001-eval.json) 包含两组逐单结果、工具步骤、字段和检索明细。管理员登录后还可读取本机 runs/evaluations 下最近十个报告。原始申报、运行标识与本地 Trace 留在隔离环境中。

## 复现

在仓库根目录完成[首次准备](../../README.md#本机启动)，确认数据库、OCR、Ollama 运行且两套知识索引已建立。完整 RAG 回归需要六篇美国站政策的本地正文。资料包目录下须有公开开发集的 inputs 和 references。每次使用新批次目录，避免覆盖已完成的预测。

```bash
set -a
source .env.example
set +a
export PYTHONPATH=backend
pack="$HOME/Downloads/O2_AI商品审核官_资料包"
batch="runs/local-$(date +%Y%m%d-%H%M%S)"
py=backend/.venv/bin/python
"$py" evals/audit.py observe --pack "$pack" --cache "$batch-ocr" &&
"$py" evals/local_suite.py --pack "$pack" --cache "$batch-ocr" --out "$batch" &&
"$py" evals/local_report.py --pack "$pack" --batch "$batch" --output "runs/evaluations/${batch##*/}.json"
```

1. 逐页用真实 PaddleOCR 提取文本框，按图片摘要保存。改变 OCR 配置后使用新缓存。评测执行时按摘要复用这些框，耗时不包含再次推理。
2. [运行器](../../evals/local_suite.py) 创建独立 PostgreSQL schema 和 Redis Stream，使用评测对象桶、临时 Pi 与 MCP 端口。两组依次执行同一组 20 单，实际调用 Worker、Pi、MCP、字段分组与 Python 判定。只在测试 MCP 进程中回放 OCR 原始输出。每组单独写入预测、规则与材料摘要和执行事件。
3. [评分器](../../evals/local_report.py) 在预测结束后才打开答案，验证 20 个单元、两组输入、策略、模型、规则和运行归属。报告原子写入。部分批次不能冒充完整评测。保留隔离运行与缓存便于复盘，重复运行会占用本机存储。

## 指标与偏差

| 指标 | Qwen3 4B | 固定策略 |
| --- | --- | --- |
| 首次机器结论和适用性联合正确 | 15/20 | 15/20 |
| 工具成功 | 72/72 | 72/72 |
| 可读字段原文匹配 | 104/104 | 104/104 |
| 原文匹配且框 IoU ≥ 0.5 | 104/104 | 104/104 |

两单预检直接结束。18 单各查一次条款、列一次材料并检查两页。工具以执行尝试、工具序号和调用标识配对，重试单独计数，缺结束事件算失败。首次审核失败计错，人工改判不覆盖原值。OCR 指标只统计实际取证页的可读标注，按同材料、同页、归一化文本和位置核对。它不衡量附签连接、缺失确认或最终合规性。

| 公开样例 | 预期 | 实际 | 解释 |
| --- | --- | --- | --- |
| 79 mm 附签，两版 | 通过 | 待复核 | 文字可以读出，无法凭文字确认附签固定 |
| 90 mm 附签，3.0 | 通过 | 待复核 | 尺寸允许附签，仍缺连接证据 |
| 完整区域缺型号，两版 | 驳回 | 待复核 | OCR 未读到型号，无法区分漏识别与真实缺项 |

同批次的两种策略结果相同。对照只衡量调度，无法推论模型调度提高了审核准确率。管理员可在评测中心选择「只看待排查」逐例核实。

## RAG

- 审核规则 40 条冻结查询，混合检索的平均 Recall@4 为 90.00%，MRR@4 为 0.956，32/40 条问题在前四项覆盖全部目标。多目标问题可获得部分召回分。
- 客服按目标文档与章节计分，开发集 Hit@4 为 20/20，留出集为 12/12。分数对应本机网页快照，重新抓取可能改变章节。
- 引用、范围和追问的离线回归为 12/12，关闭生成模型单独检查。另用真实本机模型测试英文政策咨询和引用，未评估大规模生成忠实度。

## 权限与恢复

单独统计 [MCP 跨单测试](../../backend/tests/integration/test_mcp.py) 的 1 项和[故障恢复测试](../../backend/tests/integration/test_resilience.py) 中的 11 项。2026-12-16 在隔离 PostgreSQL、Redis 消费组及真实 MCP 服务上通过 12/12。

| 检查 | 项数 |
| --- | --- |
| 跨单读取材料被拒 | 1 |
| 签名错误、令牌过期、尝试变化、租约失效、任务已结束 | 5 |
| 并发领取与旧执行者写入 | 2 |
| 证据检查点恢复、提交后未确认、重复投递 | 3 |
| SSE 游标续读 | 1 |

配置独立测试数据库、资料包、Redis 与 MCP 后，在根目录运行以下筛选。另两项匿名访问和 Trace 导出测试归在接口回归。未配置 AUDIT_TEST_BUNDLE 时用例会跳过。

```bash
backend/.venv/bin/pytest backend/tests/integration/test_mcp.py backend/tests/integration/test_resilience.py -k 'not trace_export and not unauthenticated_replay' -q
```
