> 历史实验归档。此处的模型、命令及成绩仅适用于旧版。当前配置见[本地评测](local.md)。

# B001 · 公开开发集双模型回归

10 个合成场景，每个场景 2 个规则版本，每轮共 20 单。Qwen4-35B-A3B 调度，Qwen4-Max 逐页取证，Python 按版本判定。两轮都使用相同材料清单和申报。首轮复用此前两条按完整输入匹配的 90 mm 运行。复测重新提交全部单元。预检可直接结束，模型调用数按实际发生记录。

| 轮次 | 结论与适用性均正确 | 文本 | 文本及定位 | 工具成功 | 运行 P50 / P95（秒） | Tokens |
|---|---:|---:|---:|---:|---:|---:|
| [首轮](../../evals/results/b001-live-first.json) | 15/20 | 104/116 | 104/116 | 72/72 | 17.58 / 20.18 | 150,470 |
| [复测](../../frontend/src/b001-eval.json) | 20/20 | 104/116 | 104/116 | 72/72 | 17.49 / 19.70 | 151,843 |

## 问题与改动

首轮 5 个判错单元均返回 carrier_not_allowed。检查包装图发现，包装面内的白底矩形文字框容易被当作独立附签。新版取证提示要求先看包装边缘和相对位置，再看卡片是否具有独立物理依据。字段遮挡与载体判定分开。没有改动 B001 的阈值、标注或判定逻辑。

逐单对照有 5 个从错到对，0 个从对到错。另有 7 个单元在两轮都命中结论和适用性，但原因码不同。比如图中存在多种问题时，拒绝结论可能碰巧正确。当前联合指标不验证原因码、全部证据归因或关系识别。对比用于开发集诊断，每个输入每轮取一次结果，模型采样存在波动。没有以隐藏集或真实商家图片验证泛化能力。

## 每个指标如何读

- 计分在预测之后进行。按规则版本、日期、申报、有序材料角色、页码和内容摘要匹配公开输入，之后读取标注。错误计入分母。两轮执行错误分别为 0 和 0 单。
- 全集分母包含所有可读标注。文本按同材料、同页、NFKC 规范化和去两端空白后精确匹配，定位再要求 IoU ≥ 0.5。复测中有视觉调用的单元定位命中 104/104。明确不适用的预检不会生成视觉证据。
- 工具统计以 tool_finished 为准。运行耗时来自 Trace 的 duration_ms，分位数取最近秩。没有调用模型的预检计 0 tokens，调用后缺失用量则标为未知。用量不等同账单费用。
- 代码见 [评分入口](../../evals/live_report.py)。仅保存脱敏汇总和每单指标，排除原始图片、模型响应、凭证与本地运行 ID。

## 逐单结果

| 场景 | 版本 | 预期结论 / 适用性 | 首轮原因 | 复测结论 / 适用性 | 复测原因 | 联合命中 |
|---|---|---|---|---|---|---|
| 79毫米附签 | 3.0 | pass / applicable | all_checks_satisfied | pass / applicable | all_checks_satisfied | 是 |
| 79毫米附签 | 3.1 | pass / applicable | all_checks_satisfied | pass / applicable | all_checks_satisfied | 是 |
| 90毫米附签 | 3.0 | pass / applicable | all_checks_satisfied | pass / applicable | all_checks_satisfied | 是 |
| 90毫米附签 | 3.1 | reject / applicable | carrier_not_allowed | reject / applicable | carrier_not_allowed | 是 |
| 到期当天 | 3.0 | pass / applicable | carrier_not_allowed | pass / applicable | all_checks_satisfied | 是 |
| 到期当天 | 3.1 | pass / applicable | carrier_not_allowed | pass / applicable | all_checks_satisfied | 是 |
| 型号区域不可读 | 3.0 | ambiguous / applicable | required_fact_unknown | ambiguous / applicable | required_fact_unknown | 是 |
| 型号区域不可读 | 3.1 | ambiguous / applicable | carrier_not_allowed | ambiguous / applicable | required_fact_unknown | 是 |
| 完整区域缺型号 | 3.0 | reject / applicable | carrier_not_allowed | reject / applicable | required_field_missing | 是 |
| 完整区域缺型号 | 3.1 | reject / applicable | required_field_missing | reject / applicable | required_field_missing | 是 |
| 完整单标签与关联证明 | 3.0 | pass / applicable | carrier_not_allowed | pass / applicable | all_checks_satisfied | 是 |
| 完整单标签与关联证明 | 3.1 | pass / applicable | carrier_not_allowed | pass / applicable | all_checks_satisfied | 是 |
| 明确不适用 | 3.0 | pass / not_applicable | rule_not_applicable | pass / not_applicable | rule_not_applicable | 是 |
| 明确不适用 | 3.1 | pass / not_applicable | rule_not_applicable | pass / not_applicable | rule_not_applicable | 是 |
| 编号位数不足 | 3.0 | reject / applicable | carrier_not_allowed | reject / applicable | label_number_invalid | 是 |
| 编号位数不足 | 3.1 | reject / applicable | carrier_not_allowed | reject / applicable | label_number_invalid | 是 |
| 跨源编号不同 | 3.0 | reject / applicable | carrier_not_allowed | reject / applicable | certificate_number_mismatch | 是 |
| 跨源编号不同 | 3.1 | reject / applicable | carrier_not_allowed | reject / applicable | certificate_number_mismatch | 是 |
| 非法日期 | 3.0 | reject / applicable | carrier_not_allowed | reject / applicable | certificate_date_invalid | 是 |
| 非法日期 | 3.1 | reject / applicable | carrier_not_allowed | reject / applicable | certificate_date_invalid | 是 |
