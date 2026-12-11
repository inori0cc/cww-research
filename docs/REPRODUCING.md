# 查看结果与独立复现

本说明不启动任何实验。原交付是保存证据的目录；新的复现只在另外建立的工作副本中进行。已有结果不需要模型、下载或重训。

## 先看已有输出

- [CWW 正式咨询索引](../results/application/AP2/cww_main/visible_advice/README.md)链接到每轮实际保存的 Markdown；同目录有对应 JSON。
- [LLM 可见输出目录](../results/application/AP2/qwen_ap2_main/visible_advice/)和[证据队列](../results/application/AP2/qwen_ap2_main/semantic_audit_queue.jsonl)保留原文、当轮公开证据及文件路径。
- [CWW 评分](../results/application/AP2/cww_main/scored.json)和[LLM 评分](../results/application/AP2/qwen_ap2_main/scored.json)以全部预定咨询为分母。采集中的评分不代表已经完成；最终解释见采集、评分和审阅结束后生成的[配对结果](../RESULTS.zh.md)。
- [理论结果](../theory/RESULTS.zh.md)已冻结。应用摘要与共同明细分别评价，不能把展示器补充的内容当作任一系统的语言优势。

`application.cli` 是 AP1 历史交互演示：旧摘要加可选 JSON plan。正式 v2 研究使用 `application.ap2_cww`、`application.llm_ap2` 和保存的两层 `visible_advice`，没有将旧 CLI 宣称为已评估的 v2 交互界面。

## 1. 保留原件，建立工作副本

将交付项目复制到新的独立目录，例如 `/Users/inori0cc/codex/cww_reproduction_01`。目标必须是新目录；不要在原交付或正在采集的项目中操作。保留全部既有数据、结果、permits、版本快照和清单。大模型权重不用重复复制：复制时可排除 `runtime/model`、`runtime/hf-cache` 和本地虚拟环境，随后按下文复用或恢复。

以下命令均假定当前目录是**新的工作副本根目录**。原运行使用 Python 3.13.7、Apple silicon 和 MLX；本地 LLM 不支持普通 CPU/CUDA 环境下直接照搬此后端。使用已安装的 Python 3.13 创建独立环境：

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r runtime/requirements-lock.txt
```

不要把理论依赖混装进这个模型环境；理论有自己的版本记录。新运行实际依赖身份会写入新的 permit。

## 2. 归档原 campaign，登记新有限预算

更换 `--run-label` 只会改变 permit 和结果目录名。运行器仍读取同一个 `campaign.json` 与 `runtime/execution_ledger.jsonl`，因此新 label 不会清空旧运行时间。应先在独立副本中归档旧记录，再为一次明确的复现登记有限额度并新建台账。原结果和原 permits 不删除。

下面是一次新 campaign 的登记示例，额度为 21,600 秒。运行前由复现者确认自己的范围和有限预算；不要在运行中为了避开失败或耗尽而静默扩大额度。归档目录使用新名字，已存在时程序会拒绝继续。

```sh
.venv/bin/python - <<'PY'
from datetime import datetime, timezone
from pathlib import Path
import json
import shutil

archive = Path("runtime/reproduction_origin_01")
archive.mkdir(exist_ok=False)
for name in ("campaign.json", "runtime/execution_ledger.jsonl",
             "runtime/model_identity.json", "runtime/requirements-lock.txt"):
    source = Path(name)
    if source.is_file():
        shutil.copy2(source, archive / source.name)

campaign = json.loads(Path("campaign.json").read_text())
campaign["status"] = "registered_independent_reproduction"
campaign["campaign_allowance"]["local_compute_wall_seconds_max"] = 21600
campaign["reproduction_registration"] = {
    "registered_at_utc": datetime.now(timezone.utc).isoformat(),
    "origin_archive": str(archive),
    "scope": "New named replication of the fixed AP2 inputs; original results and permits retained",
    "local_compute_wall_seconds_max": 21600,
}
Path("campaign.json").write_text(json.dumps(campaign, ensure_ascii=False, indent=2) + "\n")
Path("runtime/execution_ledger.jsonl").write_text("")
PY
```

这只在独立副本内建立新活动台账，旧台账仍在归档中。不要在同一次复现的后续批次重复这一步。同一 campaign 的开发、主运行、失败与耗时全部累计；到达额度后应停下并保留现状。

## 3. 本机复用或另机恢复模型

本机导出中的 `runtime/model` 是相对符号链接，指向同一工作区已经校验的 `work/cww_final/runtime/model`。要继续本机复用，需保留实际权重目录。移动或复制项目会改变相对链接的含义，应先查看其是否仍能解析。

**已有正常可解析的模型路径时，不运行准备脚本。** 后端加载时会按已记录的9份文件哈希校验。若复制时排除了模型，可在新的工作副本中创建指向已核验本机权重目录的链接；下面的占位路径必须替换为实际目录，已有任何目标时会拒绝覆盖：

```sh
.venv/bin/python - <<'PY'
from pathlib import Path

model = Path("runtime/model")
if model.exists() or model.is_symlink():
    raise SystemExit("Model path already exists; inspect it instead of replacing it.")
verified = Path("/absolute/path/to/verified/work/cww_final/runtime/model").resolve(strict=True)
if not verified.is_dir():
    raise SystemExit("The verified checkpoint directory is absent.")
model.symlink_to(verified, target_is_directory=True)
PY
```

如果是**另一台机器的独立副本**，只有相对链接而没有原权重，先仅移除悬空链接。下面不会删除正常链接，也不会删除任何真实权重目录：

```sh
.venv/bin/python - <<'PY'
from pathlib import Path
import subprocess
import sys

model = Path("runtime/model")
if model.is_symlink() and not model.exists():
    model.unlink()  # Remove this dangling link only; never its target directory.
elif model.exists():
    raise SystemExit("A model path already exists. Reuse/verify it; do not replace real weights.")
subprocess.run([sys.executable, "scripts/prepare_local_model.py"], check=True)
PY
```

准备脚本只恢复登记 revision `c26a38f6a37d0a51b4e9a1eb3026530fa35d9fed` 的公开 Qwen2.5-7B-Instruct 4bit 文件，逐文件核对 `runtime/model_expected_files.json`，不调用推理服务。它也会重写该工作副本的 `model_identity.json` 和 `requirements-lock.txt`，原件已在第2步归档。因此准备只用于新副本的首次恢复，不能当作已有 permit 续跑前的只读检查。

## 4. 用新名称运行固定场景

正式输入保持 `data/application/ap2_v2`。下面的目录和 label 均是新的复现名称，不覆盖 `cww_main`、`qwen_ap2_main` 或开发原件。

```sh
# 固定场景的 CWW 回放及独立评分；不调用模型。
.venv/bin/python -m application.ap2_cww --prepared data/application/ap2_v2 --out results/application/AP2/reproduce_cww_01 --max-seconds 900
.venv/bin/python -m application.ap2_score results/application/AP2/reproduce_cww_01 --prepared data/application/ap2_v2

# 本地 LLM：先记录新身份，再执行有界批次。
.venv/bin/python scripts/run_local.py --phase pilot --run-label reproduce_pilot_01 --prepared data/application/ap2_v2 --prepare-only
.venv/bin/python scripts/run_local.py --phase pilot --run-label reproduce_pilot_01 --prepared data/application/ap2_v2 --chunks 2
.venv/bin/python scripts/run_local.py --phase main --run-label reproduce_main_01 --prepared data/application/ap2_v2 --prepare-only
.venv/bin/python scripts/run_local.py --phase main --run-label reproduce_main_01 --prepared data/application/ap2_v2 --chunks 24
.venv/bin/python -m application.ap2_score results/application/AP2/qwen_ap2_reproduce_main_01 --prepared data/application/ap2_v2
```

这些是已登记场景的研究回放，不是自由输入聊天。`--chunks` 是批次数上限，不保证整组完成；同一 campaign 额度允许时，后续批次沿用原 label/permit，不重复模型准备或清空台账。上下文、超时、格式失败及中断原样保留；续跑时身份必须完全一致。请先查看进度和错误，不用重新命名来挑选更好的重复答案。

如只需旧版人工输入演示，可以在独立副本运行 `.venv/bin/python -m application.cli --interactive --show-plan`，但应明确标记 AP1，不能据此评价 v2 共享明细。

## 5. 理论包的目录适配

理论结果无需重跑。若另作理论复现，先阅读并遵守冻结的 [theory/README.md](../theory/README.md)，进入 `theory/`，为其 `requirements.txt` 建单独环境。

原文示例假定包名为 `cww_connected_study`。在本交付的嵌套结构中，按原步骤创建同级 `cww_connected_reproduction` 并切换进去后，原命令中的 `../cww_connected_study/.venv/bin/python` 应替换为 `../theory/.venv/bin/python`，或使用原理论环境的绝对解释器路径。不要改动冻结理论源文件、协议、数据和已有结果；复现应在新目录产生自己的身份记录。
