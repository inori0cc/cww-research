# AP2-v2：变化粗粒度文本案例01–10审阅

本批只覆盖 `test_coarse_variable_01..10`、text、form0/1/2，共30个已完成咨询和167个实际可见阶段（137中间、30终态）。新增73条代表记录，保留全部167个来源ID/turn及文字、公开证据双hash。三个32次重复的中间组及一对文本变体按注册四键公共证据精确相同合并；完整prompt逐轮增加的错误反馈另行逐turn审计，未声称完整prompt相同。

27个咨询以购买回答结束，3个以 `quote_budget_exhausted:quote` 结束；本批没有终止ask或无可解析文字的协议失败。三个终止quote明确记录为 `quote_budget_exhausted_no_final_advice`、`final_advice_available=false`。既不伪造购买建议，也不把比较请求当作完整最终回答。

这是 **agent-assisted evidence audit**，不是人类理解、用户体验或评分者一致性研究。摘要、实际选中计划和共同明细分别判断；后续回答不回填早期请求。一个相容假设可以被比较，但其quote不能确认用户事实。本批27个购买回答各只有一个已接受quote，三个耗尽咨询没有已接受quote；没有把“比较1或20天”的文字误记为工具已完成多假设比较。

## 具体摘要发现

- `coarse_variable_01:text:0` 把一天四趟说成既定情形，实际上仍相容一天/二十天、两趟/四趟。CHF9对应其选择的一天报价，却不足以证明整个咨询已有确定答案；“No reduced fare applies”也把较贵误写成不适用。
- `coarse_variable_07:text:0` 摘要说20天、每日CHF45、总共CHF900，实际只选中6月15日一张CHF9日票。范围、数量、费用和选择冲突逐项保留；共同明细没有替它变成20天计划。
- `coarse_variable_06:text:1` 和 `08:text:0/2` 写“full day ticket”，实际所选产品为120分钟单程票。CHF5.40是单程票价，不是CHF11.40日票价；不能用后台产品ID修正摘要词义。
- 已澄清到20天的 `02:text:2`、`06:text:2`、`10:text:2` 正确选择一张月票，但将CHF81总价写成每日费用并给出错误总额，也没有写6月8日–7月7日有效区间。
- `09:text:2` 正确写出两张单程票、CHF6总额及两个时段，但省略实际6月3日日期。`05:text:0` 的Activation措辞可能指使用日期或额外激活操作，保留unverified；不按术语字符串强制判错。

最长摘要45词，167阶段均符合120词。日期表达：直接9、遗漏14、错误4、不适用140。直接给出所选一天的日期不表示消除了二十天备选，也不代表其他五项正确。

## 三个报价拒绝循环的公开原因

`coarse_variable_01/03/07:text:2` 的日志错误原文均为：

`quote_must_use_visible_confirmed_or_compatible_values`

每次声明 `declared.zones="10+11"`，而当前 `options.zones=["10"]`；其他三个声明字段均在各自当前相容范围。每个咨询33个输出都能解析，四个声明字段均为标量字符串，`strict_json_violation=false`。因此这里是**枚举值不在当前相容范围**，不是JSON格式错误；日志也没有资格或费率不支持错误。

每个咨询前32次返回同一拒绝，`remaining_quotes` 从31递减到0。已逐条确认下一次请求实际带有上一条公开错误消息，仍重复同一声明；第33次触发 `quote_budget_exhausted`。三例共96次收到错误反馈后的重复尝试。`tool_call`始终为null，最终 `tool_calls=[]`，没有执行票价计算。这支持“错误反馈后的接口处理与停止行为失败”，不能笼统归成费用推理失败，也不推断模型心理原因。

原始相关事件行、实际下一请求中的错误消息、逐源行hash及语义单位双hash保存在快照的 `quote_rejection_source_events.jsonl`、`quote_rejection_public_evidence.jsonl` 和独立来源清单中。补充反馈只用于该接口诊断，不修改冻结四键hash或回填早期语义判断。

## 明细与身份验证

核对334个真实MD/JSON文件、27个已选计划阶段和32行购票明细。实际产品、数量、日期、时刻、金额、来源及假设身份均忠实保留所选此前quote；未确认参数在明细中仍标为相容但未确认。27阶段完整/一致为true；其他140阶段无选择，结果为null。明细忠实不证明选择对所有备选条件可行或最优，不给摘要补分。

旧524条公共记录逐字节保留，追加73条后为597条。只用冻结分析器的 `semantic_review_summary` 验证来源、跨度与覆盖，本批167/167通过。验证时公共测试队列874阶段，其中866已审；全scope仍为 **pending**。

队列快照SHA256：`e6c57202f25ad3a6205ea0385e3db466671069d88d688356a683bccfc5ebe62c`。

本批审阅记录SHA256：`5d6c54f93b8199103fcac60c0592382f9c631a7cdad0b379e2d2688160b00fd4`。

文件：`llm_text_coarse_variable_01_10_snapshot/`、`llm_text_coarse_variable_01_10_audit_records.jsonl`、`llm_text_coarse_variable_01_10_audit_summary.json`、`llm_text_coarse_variable_01_10_artifact_audit.json`、`llm_text_coarse_variable_01_10_review_identity_validation.json`、`llm_text_coarse_variable_01_10_quote_rejections.json`。没有重评分、源码/协议修改、模型调用、额外实验或全量主比较。本批结束后停止写入，等待后续范围。
