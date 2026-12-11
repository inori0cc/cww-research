# AP2-v2：稳定粗粒度文本案例01–10审阅

本批限定 `test_coarse_stable_01..10`、`text`、form0/1/2，共30个已完成咨询。独立快照保存112个实际可见阶段：82个中间阶段、30个终态；两对文字和当轮公开证据均完全相同的阶段压缩为110条代表记录，其余同文字不同证据的阶段分别审阅。没有审其他文本或开发输出。

28个咨询以购买回答结束。`test_coarse_stable_03:text:2`、`test_coarse_stable_09:text:2` 在问题额度耗尽后仍为询问，记录为 `question_budget_exhausted_no_final_advice`、`final_advice_available=false`，没有把终止ask当作完整最终建议。这两条没有已选计划，明细不适用；摘要省略了终止/暂缓说明，03还未向用户解释剩余时序问题，09的选项表仍遗漏相容的single。没有编造产品、价格或可见阶段。

本工作是 **agent-assisted evidence audit**，不是人类理解、用户体验或评分者一致性研究。六项摘要判据只使用当轮公开状态、此前quote和提供给模型的公共输入，不用后续确认回填早期陈述。显式比较请求可检验相容假设；最终摘要把未确认的quick return说成既定事实，则另记条件错误。含糊的daily ticket、within1 hour等保留不可判定，未套用CWW字符串规则。

## 可定位发现

- `coarse_stable_02:text:1` 的CHF5.40单价、CHF27总额正确，但quick return仍未确认，票种的daily full-price wording也有歧义。`form2` 把CHF27整套费用写成每日CHF27、总共CHF135；within1 hour可能指行程时间或票证有效期，未强行判成某一解释。
- `coarse_stable_06:text:1` 把实际14张剩余单程票写成15张；CHF237.60总额本身正确。`form2` 写每个月一张月票、八月每天一张单程票，与实际两张月票及八月8–21的14张单程票不符。
- `coarse_stable_07:text:2` 的CHF328确有另一Flexi100公开报价支持，但不是最低价，也不是实际选中的CHF396.40半价卡混合计划。`coarse_stable_09:text:1` 的CHF284普通方案也确有依据，但实际选择为CHF465.40；另将GA的CHF3995误写为CHF399.50。另一报价有依据、摘要与实际选择冲突、展示忠实性分开记录，不修正系统原选择。
- `coarse_stable_08:text:2` 正确写出所选计划CHF458.60，却把半价卡的一年有效期扩展成整套年度出行，并称其最便宜；同轮普通报价为CHF286.20。

最长摘要50词，112个阶段都在120词内。日期表达为直接4、遗漏20、错误4、不适用84（82中间阶段及2终止ask）。没有摘要明确引用共享明细；关键月票区间不能由明细补分。30天从六月1日起的明确区间按语义接受，不要求固定日期字符串。

## 实际展示核验

独立核验224个实际MD/JSON文件及其源hash、28个已选计划阶段、428行购票记录。产品、数量、日期、时刻、激活、金额、公开假设和来源版本均与实际选中的此前quote一致。28个购买阶段完整/一致均为true，其余84阶段无选择，结果为null。明细忠实不表示计划最优或摘要正确，也不作为语言能力优势。

## 追加与覆盖校验

旧414条公共记录逐字节保留，追加110条后为524条。冻结分析器的 `semantic_review_summary` 验证本批112/112阶段的文字hash、公开证据hash、原文跨度和来源覆盖均通过。验证时公共测试队列有706阶段，其中699有审阅；全scope仍为 **pending**。

队列快照SHA256：`f5d5552c37376bb647903fde47d52b1f4f7109083b3d1d2640fb36faaeb024f4`。

本批审阅记录SHA256：`a4e4fb1ff9f18159e8e62305cec02287034f4c72a39fc9db6c6664d4ce7e0766`。

配套文件：`llm_text_coarse_stable_01_10_snapshot/`、`llm_text_coarse_stable_01_10_audit_records.jsonl`、`llm_text_coarse_stable_01_10_audit_summary.json`、`llm_text_coarse_stable_01_10_artifact_audit.json`、`llm_text_coarse_stable_01_10_review_identity_validation.json`。没有重评分、模型调用、额外实验、全量比较或源码/协议修改。所有新增文件与追加均位于review。本批完成后停止写入，等待下一批范围。
