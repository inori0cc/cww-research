# CWW：语言知识粒度、输入精度与输出保真

2026-12-11 的独立探索性研究包。使用已有 Optima 真实受访者，重新选择规则数量，并让同一批冻结模型贯穿三个研究问题。未运行 LLM，未将历史持票模式当作购票最优方案。

先读 [中文结果](RESULTS.zh.md)，实验约定见 [PROTOCOL.md](PROTOCOL.md)，执行中的澄清和补充见 [PROTOCOL_AMENDMENTS.md](PROTOCOL_AMENDMENTS.md)。原发布版本不在此包中修改。

| 问题 | 本轮实现 | 主要输出 |
|---|---|---|
| RQ1：怎样用有限语言规则保留有证据的关联？ | B 五档、C 三档硬类别、E 同三档信息的共享激活；每目标训练内选择最小饱和前缀 | `results/rq1/`、[规则证据卡](results/rq1/rule_cards.md) |
| RQ2：对该知识库，需要知道什么、精确到什么程度？ | 已知精确距离，对四个类别字段穷举相容输入；五种询问策略 | `results/rq2/summary.csv`、逐人结果和冻结状态 |
| RQ3：固定篇幅下，哪些表达保留什么信息？ | 同一状态的三种解码，四档字符预算，独立可见文字反解 | `results/rq3/summary.csv`、可见文本及逐人恢复指标 |

主要表示只使用 B/C/E。E 不恢复 C 已合并的原始回答差别，也不验证自然词义或连续边界平滑。原 D、浅树和词义扰动不是本轮新增主实验。统计方法用来验证语言知识的证据，项目不声称这些关联只有 CWW 能发现。

## 环境与复现

实际运行环境为 Python 3.13，直接依赖版本见 `requirements.txt`。本包含固定数据、原划分、训练模型、协议、代码、测试与结果，默认拒绝覆盖已经完成的正式运行。

查看现有结果不需要重新训练。在包根目录使用已安装依赖的 Python：

```bash
python -m pytest -q
python -m connected.presentation --root .
```

重新运行时，先创建新的目录，只复制代码、数据、协议与引用清单，避免覆盖原结果。例如，从本包根目录执行：

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -c 'from pathlib import Path; import shutil; p=Path("../cww_connected_reproduction"); p.mkdir(exist_ok=False); [shutil.copytree(x,p/x,ignore=shutil.ignore_patterns("__pycache__")) for x in ("connected","empirical","tests","data")]; [shutil.copy2(x,p/x) for x in ("PROTOCOL.md","PROTOCOL_AMENDMENTS.md","REFERENCE_MANIFEST.json","requirements.txt")]; (p/"results").mkdir()'
cd ../cww_connected_reproduction
../cww_connected_study/.venv/bin/python -m connected.budget --root . --protocol PROTOCOL.md --max-seconds 900
../cww_connected_study/.venv/bin/python -m connected.replay --root .
../cww_connected_study/.venv/bin/python -m connected.decode --input results/rq2/primary_snapshots.jsonl.gz --out results/rq3 --max-seconds 900
../cww_connected_study/.venv/bin/python -m connected.diagnostics --root .
../cww_connected_study/.venv/bin/python -m connected.presentation --root .
../cww_connected_study/.venv/bin/python -m pytest -q
```

上述路径假设本包目录名为 `cww_connected_study`。如改名，请相应调整解释器路径。复现使用新的冻结记录；不要删除原包的 `freeze.json` 来重跑。每次主命令的上限为900秒。若因环境性能中断，先保留日志和部分文件，再核查原因；不要缩小受访者队列或调整参数后将其当作原运行。

## 代码与审计

- `connected/budget.py`：内层预算选择、冻结模型、外层语言摘要评价及按人重抽样。
- `connected/replay.py`：精确完成输入枚举、证书、训练频数、固定计划选择和逐人回放。
- `connected/decode.py`：固定事实菜单、独立可见文本反解及按人评价。
- `connected/diagnostics.py`：12项固定原始回答组对比；描述性补充，不重新训练。
- `connected/presentation.py`：仅从已完成结果生成证据卡和图，不参与选择。
- `empirical/`：从原发布版复制的依赖；其来源与哈希在 `REFERENCE_MANIFEST.json`。
- `tests/`：机制、信息隔离、文字反解及独立复核测试。
- `results/independent_review.json`、`results/chain_independent_review.json`：由另一 agent 完成的计算审查，不是外部同行评审。
- `RELEASE_MANIFEST.json`：本包发布文件的哈希清单。

原始数据与处理来源见 `data/provenance.json`。受访者按人划分，GA 与半价卡分别报告。结果属于已经多次分析过的历史队列上的探索性研究；条件性重抽样区间不涵盖重新训练的不确定性，也不产生独立外部验证。
