> 历史实验归档。此处的模型、命令及成绩仅适用于旧版。当前配置见[本地评测](local.md)。

# B001 视觉与规则评测

在 20 个公开单元上，单页中文 OCR 与规则的联合正确数从 11 提升到 20。两版各有 10 个单元，覆盖 10 种配对场景。下面的视觉实验使用本机 Apple Vision 和 Python 规则引擎。逐例结论、适用性、原因码、数据摘要和原生识别器版本见[测量记录](../../evals/results/b001-visual.json)。

| 公开集方案 | 判对单元 | 3.0 / 3.1 | 同页、同值且 IoU ≥ 0.5 的可读字段 |
| --- | ---: | ---: | ---: |
| 整页文字 OCR | 11/20 | 5/10、6/10 | 114/116 |
| 加入标签边框、外包装和连续连接线 | 16/20 | 8/10、8/10 | 114/116 |
| 在完整清晰的边框内检查字段缺失 | 18/20 | 9/10、9/10 | 114/116 |
| 对边框内部二次 OCR，复原受连接线干扰的型号 | 20/20 | 10/10、10/10 | 116/116 |

正确要求协议输出有效，且 label、applicability 均与参考一致。最终输出为 9 个 pass、9 个 reject、2 个 ambiguous。按两版都判对计算为 10/10 个场景。官方开发集质量函数 Q 为 1.0，执行错误、缺失和非法记录均为 0。评分器单独对题包参考输出重算，得到 20/20 的上限对照。以上均是公开合成练习材料的测量。

**证据。** 字段核验在相同材料和源页匹配 NFKC 和首尾去空白后的完整文本，再检查行框 IoU。116 个字段限于可读真值。三个公开标注目标单独使用题包的联合计分器，核验材料、页码、文本值或 null、状态、结论和区域，最终为 3/3。被遮挡的型号保留可辨认字段名，并用同行实际像素定位遮挡区。

**独立样例。** 自建生成器以 seed 5173 绘制新编号、字体大小、布局和连接线。12 个场景各应用两个版本，预期结论在首次识图前冻结于提交 `b25c991`。基线为 15/24，候选为 24/24，候选可读字段定位 152/152。场景涉及 80 和 100 mm 等号、重复标签冲突高于过期、作废旧标签、同号证明期限冲突、跨标签字段、遮挡与明确不一致并存、连接中断、未提交证明、适用条件未知与假。该集合规模小且由项目作者编写。结果涵盖平面模拟材料，真实相机照片和竞赛隐藏集尚无测量。

**反馈回归。** 对公开输入中小于 100 mm 的 4 单应用附签修复，其余 16 单作为保护集。局部重读将修复集从 2/4 提升到 4/4，保护集两次均为 16/16。为验证门槛，在内存中改错一条保护集结论后，保护集降至 15/16，门槛阻止激活。

## 复现

macOS 需要 Apple Vision 和 Swift 编译器；Python 使用仓库 backend 环境。先把 `PACK` 指向本地资料包，生成仅以输入 PNG 为来源的 OCR 观测。以下命令在仓库根目录运行。

```sh
PACK="$HOME/Downloads/O2_AI商品审核官_资料包"
PY=backend/.venv/bin/python
mkdir -p runs/b001-visual
swiftc -O backend/app/tools/native/vision.swift -o runs/b001-visual/vision
export AUDIT_OCR_BIN="$PWD/runs/b001-visual/vision"
"$PY" evals/audit.py observe --pack "$PACK" --cache runs/b001-visual/ocr
for mode in ocr-text ocr-layout ocr-completeness ocr-rules; do
  "$PY" evals/audit.py predict --mode "$mode" --pack "$PACK" --cache runs/b001-visual/ocr --output "runs/b001-visual/public-$mode.jsonl"
  "$PY" evals/audit.py score --pack "$PACK" --output "runs/b001-visual/public-$mode.jsonl"
done
"$PY" evals/audit.py reference-check --pack "$PACK"
"$PY" evals/evidence.py predict --pack "$PACK" --cache runs/b001-visual/ocr --output runs/b001-visual/annotations.jsonl
"$PY" evals/evidence.py score --pack "$PACK" --output runs/b001-visual/annotations.jsonl
"$PY" evals/feedback_gate.py --pack "$PACK" --baseline runs/b001-visual/public-ocr-completeness.jsonl --candidate runs/b001-visual/public-ocr-rules.jsonl
"$PY" evals/feedback_gate.py --pack "$PACK" --baseline runs/b001-visual/public-ocr-completeness.jsonl --candidate runs/b001-visual/public-ocr-rules.jsonl --inject-protected-regression
```

自建集生成步骤需要 Pillow 和中文字体。默认使用 macOS 自带的 Hiragino Sans GB。给 `--font` 传入其他字体会改变输入，应单独记录。

```sh
python3 -m pip install Pillow
python3 evals/holdout.py --pack "$PACK" --out runs/holdout
"$PY" evals/audit.py observe --pack runs/holdout --cache runs/b001-visual/holdout-ocr
for mode in ocr-text ocr-rules; do
  "$PY" evals/audit.py predict --pack runs/holdout --cache runs/b001-visual/holdout-ocr --mode "$mode" --output "runs/b001-visual/holdout-$mode.jsonl"
  "$PY" evals/audit.py score --pack runs/holdout --output "runs/b001-visual/holdout-$mode.jsonl"
done
```

## 直接 VLM 对照入口

`direct-vlm` 将同一单元的原图、角色、申报和规则全文交给一次模型调用。候选 `vlm-rules` 对每页调用相同模型提取事实，再应用规则。两者读取相同的 `VISION_BASE_URL`、`VISION_MODEL`、`VISION_API_KEY`。运行时保存模型名、服务端版本及供应商用量，以便核账。当前测量仅包含上表的本地 OCR 方案。在线 VLM 对比需有获授权的服务地址和凭证。

```sh
for mode in direct-vlm vlm-rules; do
  "$PY" evals/audit.py predict --pack "$PACK" --mode "$mode" --output "runs/b001-visual/public-$mode.jsonl"
  "$PY" evals/audit.py score --pack "$PACK" --output "runs/b001-visual/public-$mode.jsonl"
done
```

原生 OCR 在实时服务中通过 `AUDIT_VISION_MODE=ocr`、`AUDIT_OCR_BIN` 选择。Pi 和 embedding 的模式独立配置。本页耗时未涵盖排队、对象存储、Pi 调度或远程调用，OCR 场景缓存使迭代能复用相同输入识别结果。
