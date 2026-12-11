# 最终交付使用路径检查

检查时间：2026-12-11T03:03:30.383384+00:00。本次仅阅读文档、源码、目录和现有评分快照；没有导出、模型加载、下载、实验或测试，也没有编辑应用、协议、输入、运行入口或其他文档。唯一新写入文件为本报告。

结论：在当前工作区保留的前提下，导出结构及模型复用设计相容；阅读已有结果不依赖模型。正式交付仍需完成采集/汇总，再补足下面的使用说明。当前没有执行实际导出，不能把静态路径核对称为已通过导出运行测试。

## 已核对的一致项

- `scripts/export_release.py:11–29` 的默认目标为 `/Users/inori0cc/codex/2026-12-10/chatgpt-conversation-6b1aa013-c280-83ed-ada4-4/outputs/cww_final`，并拒绝覆盖已有目录。
- 除模型和缓存外，导出复制项目相对结构。`application/catalogue.py`、`scripts/run_local.py`、`scripts/paired_analysis.py` 均以自身文件位置确定根目录；正式输入、来源、理论表、应用结果和模型身份使用项目内相对位置。
- README 和概览中现有的方案、协议、理论结果链接都存在。`data/application/ap2_v2`、`models/demo/rules.json`、完整 CWW `scored.json` 和真实 `visible_advice/README.md`/`index.json` 均存在。
- `runtime/model_identity.json` 的 `model_directory` 是 `runtime/model`；9个期望文件及身份清单存在。这里只检查路径/清单，没有重新读取4.28GB权重计算哈希。
- 导出模型链接将是 `runtime/model -> ../../../work/cww_final/runtime/model`。它在当前工作区解析至已存在的 `work/cww_final/runtime/model`。`copytree` 忽略 `runtime/model` 和 `hf-cache`，因此无需重复打包权重。
- 20份应用Python源文件仍匹配 `cww_main/run_manifest.json`。正式 permit 中7份运行/依赖/协议文件的哈希也全部一致。采集期间的冻结没有因本检查改变。

## 需 root 处理的使用说明缺口

| 编号 | 定位及事实 | 对导出用户的影响 | 最小处理建议 |
| --- | --- | --- | --- |
| D1：正式应用入口与旧演示须分开 | `README.md:26–40` 主要给 LLM 整批复现命令，没有直接链接已保存的可见咨询。`application/cli.py:21–28` 使用旧 demo 规则、`CWWAdvisor.act` 的原始 `visible_text` 和可选 JSON plan，没有调用 v2 presentation。 | 用户容易只找到旧CLI，或误以为必须先运行模型才能看应用。旧CLI不能被称为本次已评估的120词摘要＋共享明细入口。 | README先链接 `results/application/AP2/cww_main/visible_advice/README.md`、最终LLM对应可见轨迹以及 `application/AP2_INTERFACE.md`。明确 `application.cli` 是AP1历史交互演示；正式 v2 是 `application.ap2_cww` 研究回放及两系统的 `visible_advice` MD/JSON。当前没有宣称存在新的v2自由交互UI。 |
| D2：跨机器断链恢复缺一步 | `scripts/export_release.py:50–61` 建相对模型链接，并称另机可运行 `prepare_local_model.py`。该脚本 `:33–35` 先 `target.mkdir(exist_ok=True)`。 | 只搬走输出目录时，模型链接可能变成悬空链接；该路径已是一个链接而目标目录不存在，直接mkdir不能把它变成模型目录。单独运行所给恢复脚本不完整。 | 不改冻结代码。README区分本机/另机：本机需保留原work权重目录；另机在独立复现副本中先确认并仅移除悬空的 `runtime/model` 链接，再运行准备脚本，保持原交付证据不变。不得删除本机链接的实际目标权重。 |
| D3：新run-label不等于新campaign额度 | `scripts/run_local.py:103–113` 读取整个 `runtime/execution_ledger.jsonl` 并从 `campaign.json` 总额度减去所有已记录耗时；新label只改变permit/output名。README虽要求“独立副本、登记新预算”，没有给出该初始化的具体步骤。 | 复制完整交付后照抄五条命令，会继续使用旧campaign的剩余额度；如果原额度已用尽，会直接停止。更换label不会重置它。 | 在复现说明中写明：只在新的工作副本登记新campaign与独立台账；先保留原campaign/台账为只读证据。不要建议删除正式台账或绕过预算。给出具体初始化步骤后再给运行命令。 |
| D4：模型准备不是纯只读校验 | `scripts/prepare_local_model.py:44–54` 即使没有缺失权重，也会更新 `model_identity.json` 的时间/环境，并重写 `requirements-lock.txt`。这些文件在已有permit身份内。 | 将准备步骤当作每次续跑的前置检查，会令已有permit与新的文件hash不同，续跑被正确拒绝。 | 明确“准备仅用于新复现副本的首次恢复；已有已验证本机权重及同identity续跑不要重复准备”。README现有“原身份一致才能续跑”正确，但应把这一步副作用说清楚。 |
| D5：冻结理论README的示例目录名未适配嵌套交付 | `theory/README.md:29–43` 在复制后调用 `../cww_connected_study/.venv/bin/python`，并说明假设包名为cww_connected_study。当前导出中包名是 `theory`。 | 用户直接复制整段时解释器相对路径不存在；这是原README已提示的改名适配问题，不是理论代码缺陷。 | 保持theory原件不动。在根README给本交付结构的适配说明：先 `cd theory`；按原步骤创建同级复现目录后使用 `../theory/.venv/bin/python`，或记录该虚拟环境的绝对解释器路径。模型依赖与理论依赖用各自环境，不混装两份不同版本的lock。 |

正式 v2 CWW 的现有命令可以作为“新名称的固定场景回放”展示，不能冒充自由输入交互，也不要覆盖正式证据：

```sh
# 从独立工作副本的项目根目录执行；本次检查没有执行它们。
python -m application.ap2_cww --prepared data/application/ap2_v2 --out results/application/AP2/reproduce_cww --max-seconds 900
python -m application.ap2_score results/application/AP2/reproduce_cww --prepared data/application/ap2_v2
```

如果 root 只需要用户查看最终输出，直接链接已收集的Markdown/JSON即可，无需任何上述回放。

## 因正式采集未结束而正常待办的事项

这些项目不能当成已完成交付的通过项，但在当前采集中属于正常状态：

- `outputs/cww_final` 尚未创建；导出未运行，符合不提前发布未完成结果的要求。
- `PROJECT_OVERVIEW.zh.md:21` 的 `RESULTS.zh.md` 链接目前尚无文件；对应配对结果目录也尚未生成。待最终分析写入后再导出，当前不是代码路径拼错。
- 本次读取到的最近保存评分：CWW主集288/288完成；LLM主集仍为部分覆盖。评分中的288是预定分母，不能当作288条已完成。具体进度会继续变化，本报告不替代最终运行台账。
- `export_release.py:31–40` 要求两系统各288条全部completed，且有 `RESULTS.zh.md`，当前会阻止过早导出。这一检查接受已完成的协议失败，符合保留失败的要求，不要求每条都答对。
- 最终可见语义审读、配对表、失败摘要、LLM可见轨迹导航，以及完成后 `RELEASE_MANIFEST.json`/模型链接实际解析，应在root完成正式采集后复核。导出器不独立判断所有审阅是否完成，不能仅凭导出成功就声称语义审计完成。

## 本次检查边界

没有启动任何README命令、导出脚本或模型；没有创建测试链接或复现目录。断链恢复问题来自已读代码的路径顺序，非故意触发的现场失败。最终导出的实际复制结果和完成状态尚未验证。所有改进建议交给root做文档适配；本审计没有修改冻结文件。
