# 中文条款检索基准

40 条手工编写的中文查询对应 16 条 B001 版本查询和 24 条进阶知识查询。其中 14 条标注了多个相关段落。题目、查询范围和相关条款在运行模型前冻结于提交 `8afa71c`。每版 B001 从该版条款及总则、补充说明的 36 段中搜索。知识查询从 R001–R060 全文及共用说明的 89 段中搜索。进阶语料只用于查询。

| 检索方法 | Recall@4 | MRR@4 | 错版本命中 |
| --- | ---: | ---: | ---: |
| BM25 | 0.8792 | 0.9396 | 0 |
| BGE Dense | 0.8958 | 0.9396 | 0 |
| RRF | 0.9000 | 0.9563 | 0 |

**延迟。** Apple M2，8 GB，macOS，Qdrant 1.16.2 容器通过本机 HTTP 提供服务。预热 40 次，随后连续运行 20 轮，每轮把全部 40 道题按固定随机种子打乱，单并发，800/800 成功。RRF 全流程 P50 6.69 ms、P95 8.38 ms。逐样本扣除查询向量生成时间后，P50 2.87 ms、P95 3.95 ms。全流程包含重新编码查询、分词、数据库往返和服务端融合。此基准衡量已预热的小规模语料检索。

**评分。** 每道题的 Recall@4 为前四项覆盖的 gold 条款数除以该题 gold 数；MRR@4 取首个相关条款排名的倒数，未命中记零。两者均对 40 道题取等权平均。三种方法使用相同过滤范围，RRF 各取 20 个候选。运行前按索引逐条校验全部有效载荷。结果保留查询 ID、各方法排名、每次延迟及模型与机器版本。自建的规则检索查询集衡量本仓库的中文练习语料。

## 复现

在仓库根目录将 `AUDIT_RULE_DIR` 设为本地题包的规则目录。以下命令安装本地推理依赖、拉取指定版本的权重并写入本地模型目录。进程启动时验证模型和 tokenizer 的 SHA-256。ONNX Runtime 使用 CPU，两条算子内线程，按 CLS 向量作 L2 归一化。

```bash
export AUDIT_RULE_DIR="/path/to/student-bundle/01_规则包"
uv sync --project backend --locked
uv pip install --python backend/.venv/bin/python -r backend/app/retrieval/requirements-local.txt
export AUDIT_EMBEDDING_DIR="$PWD/local-data/bge-small-zh-v1.5"
export AUDIT_EMBEDDING_MODE=local
export AUDIT_QDRANT_URL=http://127.0.0.1:56333
export PYTHONPATH=backend
mkdir -p "$AUDIT_EMBEDDING_DIR"
model_url=https://huggingface.co/Xenova/bge-small-zh-v1.5/resolve/75c43b069aac4d136ba6bc1122f995fedcfd2781
curl -fLsS "$model_url/onnx/model_quantized.onnx" -o "$AUDIT_EMBEDDING_DIR/model_quantized.onnx"
curl -fLsS "$model_url/tokenizer.json" -o "$AUDIT_EMBEDDING_DIR/tokenizer.json"
docker compose up -d qdrant
backend/.venv/bin/python -m app.retrieval.index --rule-dir "$AUDIT_RULE_DIR"
backend/.venv/bin/python -m app.retrieval --rule-dir "$AUDIT_RULE_DIR" --scope knowledge "盒子没有明确定义小尺寸，老师提供的阈值能用吗？"
backend/.venv/bin/python evals/retrieval.py --rule-dir "$AUDIT_RULE_DIR" --output runs/retrieval
```

原始记录见 [40 题](questions.jsonl)、[机器及指标](measured/report.json)、[逐题排名](measured/rankings.json) 和 [800 次采样](measured/latency.csv)。
