# 最终理论结论核对

完成时间：2026-12-11T02:21:25.393373+00:00

结论：12项关键数字、方法身份和边界与现有冻结证据一致，未发现数值冲突。初读发现两处文字歧义，已由文档负责人修复，本审计已复验。正式采集状态也已由负责人更新。

审计对象为 `docs/RESEARCH_PLAN.md`、`docs/THEORY_AND_TRANSFER.md`、根目录 `PROJECT_OVERVIEW.zh.md` 和 `docs/CLAIM_LEDGER.md`。没有重跑理论、测试或模型，没有编辑被审文档、theory或应用源码。

## 12项证据核对

| 项目 | 文档位置 | 核对结果及主要证据 |
| --- | --- | --- |
| T01 队列、标签率、稀疏组合和划分 | `docs/RESEARCH_PLAN.md:23`；`PROJECT_OVERVIEW.zh.md:13` | 1522人、758/170阳性、49.8%/11.2%、231组合及189个不足10人的组合均一致；5外折×3内折按人划分。 证据：`theory/results/cohort.json`；`theory/data/people.csv`；`theory/data/splits.csv`；`theory/PROTOCOL.md`（数据与方法保持项） |
| T02 B/C/E 和 Type-1 身份 | `docs/RESEARCH_PLAN.md:33`；`docs/THEORY_AND_TRANSFER.md:9` | B保留五档硬态度；C合并{1,2}/{3}/{4,5}；E保持同一等价类并增加0.25中档激活。距离仍为三词模糊词典。文档没有把Type-1工程实现冒称原Interval Type-2完整复现，亦未把E当实测词义。 证据：`theory/empirical/rq1_exploratory.py`（attitude_embedding / fit_exploratory）；`theory/empirical/vocabulary.py`（Type-1; fit_vocabulary）；`theory/PROTOCOL.md`（表示保持项） |
| T03 支持门槛与95%规则预算 | `docs/RESEARCH_PLAN.md:35`；`docs/RESEARCH_PLAN.md:43`；`docs/RESEARCH_PLAN.md:45` | N≥30/M≥15/n_eff≥30、最多两不同字段和min匹配保持。训练内从0–24排序前缀选同时达到最大Cb/Ab的95%的最小K。不是95%真实信息、统计等效或全局最少规则。 证据：`theory/PROTOCOL.md`（RQ1规则预算）；`theory/connected/budget.py`（rule_statistics; prefix_curve; choose_budget）；`theory/results/rq1/freeze.json` |
| T04 RQ1覆盖、关联与重复质量 | `docs/RESEARCH_PLAN.md:51`；`docs/CLAIM_LEDGER.md:7` | Cb 0.8675→0.9326、Ab 0.06175→0.07789、重复质量67.7%→76.7%均正确。C-B半价区间为正，同时冗余增加；E没有稳定增益的表述成立，但不能改成等效或普遍优势。 证据：`theory/results/rq1/selected_summary_ci.csv`（half B/C: Cb,Ab,redundancy_fraction）；`theory/results/rq1/paired_summary_comparisons.csv`（C-B/E-C: Cb,Ab）；`theory/RESULTS.zh.md`（RQ1主表） |
| T05 RQ2确定证书、停止和可见快照 | `docs/RESEARCH_PLAN.md:57`；`docs/RESEARCH_PLAN.md:61`；`docs/CLAIM_LEDGER.md:8`；`docs/THEORY_AND_TRANSFER.md:37` | 375完成输入、同激活中性对比d、1e-12容差与全部支持/同状态的确定条件一致。两处初读歧义已由文档负责人修复并复验：保持未决的知识不足/域外停止有别于确定；快照不保存尚未问的隐藏原值。 证据：`theory/PROTOCOL.md`（RQ2证书和知识不足停止）；`theory/connected/replay.py`（classify_completions; snapshot）；`theory/results/rq2/RESULTS.md`（知识不足停止）；`theory/results/rq2/primary_snapshots.jsonl.gz`（first initial known_state schema inspected） |
| T06 RQ2问数、披露量与覆盖数值 | `docs/RESEARCH_PLAN.md:75`；`docs/THEORY_AND_TRANSFER.md:51`；`PROJECT_OVERVIEW.zh.md:8` | B精问少0.142问；C/E粗精少披露1.478/1.337 bits、总问数差区间含0。两票确定覆盖94.94/95.66/93.17%。文档正确区分少问、少披露、标签准确率及实际人类负担。 证据：`theory/results/rq2/summary.csv`；`theory/results/rq2/paired_bootstrap.csv`；`theory/results/rq2/RESULTS.md` |
| T07 各自模型一致与跨表示差异 | `docs/RESEARCH_PLAN.md:75`；`docs/THEORY_AND_TRANSFER.md:43`；`docs/CLAIM_LEDGER.md:8` | 15种表示×策略终态均匹配各自完整模型，C/B半价全状态一致率0.820630749→82.1%。未把模型保真转成真实持票或费用准确性，也未把跨表示少问当作保持同一判断。 证据：`theory/results/rq2/summary.csv`（all_terminal_statuses_match_full）；`theory/results/representation_state_agreement.csv`（a=C,b=B,task=half）；`theory/PROTOCOL_AMENDMENTS.md`（事后跨表示描述检查） |
| T08 RQ3身份、权重与ask分母 | `docs/RESEARCH_PLAN.md:79`；`docs/RESEARCH_PLAN.md:85` | 27396=1522×3×6；人内终止先平均五策略，再初始/终止各半。每表示真实初始ask1521，不用None识别取代问句恢复。C/E初始全为粗问的限制已披露。 证据：`theory/results/rq2/primary_validation.json`；`theory/results/rq3/execution.json`；`theory/results/rq3/protocol.json`（person_weighting）；`theory/results/rq3/post_run_audit.json`（actual_ask_precision_counts） |
| T09 RQ3字符、码本、形状误差与机器反解边界 | `docs/RESEARCH_PLAN.md:79`；`docs/RESEARCH_PLAN.md:81`；`docs/RESEARCH_PLAN.md:85`；`docs/THEORY_AND_TRANSFER.md:61`；`PROJECT_OVERVIEW.zh.md:9` | 60/100/140/180是字符预算，非词数或token。3+6有限词典与原优化解码算法身份分清；C140组合0.0799673/单词0.1098845、C100组合0.4345865正确；60程度优先支持完整恢复为0。机器反解不是人类理解研究或通用最短篇幅证明。 证据：`theory/results/rq3/protocol.json`；`theory/results/rq3/public_codebook.json`（3 singles + 6 adjacent convex combinations）；`theory/results/rq3/summary.csv`（C: method/budget rows）；`theory/results/rq3/READOUT.md` |
| T10 域外1人及原因遗漏 | `docs/RESEARCH_PLAN.md:87`；`docs/THEORY_AND_TRANSFER.md:61`；`docs/CLAIM_LEDGER.md:9` | 每表示1名域外者仍在分母，6主要快照、两票均insufficient。out_of_domain字符串状态分母0不等于无人域外；零误述不证明域外原因恢复。各文档已正确保留此缺口。 证据：`theory/results/rq3/post_run_audit.json`（out_of_domain_source_flag_audit）；`theory/results/chain_independent_review.json`（rq3.domain_issue）；`theory/results/rq2/summary.csv`（out_of_domain_n） |
| T11 应用显式备选不是模糊编码收益证据 | `docs/RESEARCH_PLAN.md:91`；`docs/THEORY_AND_TRANSFER.md:77`；`PROJECT_OVERVIEW.zh.md:21`；`docs/CLAIM_LEDGER.md:15` | 72语义+216注册文本直接给备选；216条实际visible_text未用quick_or_edge。公共词典中存在该词并不等于本实验使用它。费用来自费率工具，历史背景不删产品、不补隐藏行程；共享明细不计语言优势。 证据：`data/application/ap2_v2/preparation.json`；`data/application/ap2_v2/public_inputs.jsonl`（actual visible_state/visible_text）；`data/application/ap2_v2/transfer_manifest.json`；`theory/PROTOCOL.md`（历史持票任务与购票最优性分离） |
| T12 探索性、条件区间与已有验证身份 | `docs/RESEARCH_PLAN.md:25`；`docs/RESEARCH_PLAN.md:27`；`PROJECT_OVERVIEW.zh.md:13`；`docs/CLAIM_LEDGER.md:3` | 45项为已有发布日志，本次未重跑；2000次按人bootstrap条件于冻结模型/已选规则，不含重训选择不确定性。历史队列重复分析、主表未统一多重校正、不是外部验证均已披露。 证据：`theory/results/rq1/selected_summary_ci.csv`（unit/uncertainty_scope/interval）；`theory/results/rq2/paired_bootstrap.csv`（scope/replicates）；`theory/results/rq3/protocol.json`（bootstrap）；`theory/results/pytest.log`；`theory/results/release_validation.json`；`theory/results/chain_independent_review.json` |

## 审计过程中已修复的文字

- **F01，已复验**：原文“只有所有输入均获支持且结论一致才停止”。确定判断条件被误写成所有停止条件。 已改为确定判断，并另写支持不足/域外可保留未决停止；THEORY_AND_TRANSFER进一步写清剩余目标全无支持的条件。
- **F02，已复验**：原文“精确原值、模型身份、支持、范围、实际下一问及来源类型一同存入快照”。可能误解为未问汽车/态度真值也写入可见快照。 已明确精确distance以及其余字段allowed/level，未问原值不进入快照。

## 执行状态与核验边界

现写CWW288已保存、12次开发运行已完成、正式LLM采集中，无完整主比较结论。

只有已有文件的计数、简单数值差异和哈希被直接复核。5份关键理论源/协议/测试文件与原审查清单一致；20份应用Python源码仍匹配正式CWW运行身份。45项通过来自保存的发布日志，不冒充本轮新测试。

统计区间、模型回放及外部论文引用内容没有重新验证；机器恢复与Type-1实现的结论基于实际本地协议和产物。本审计不报告正式LLM效果，也不形成真人理解或外部人群验证。完整观察数值、CSV选择条件与文件SHA256保存在同名JSON。

审计者只写本MD与JSON；改文由root/文档负责人完成。
