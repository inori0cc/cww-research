# AP2-v2：回归边界文本01–04审阅

本批只覆盖 `test_boundary_01..04` 的text三种form，共12咨询。这是**重复开发案例的回归组**，不是新边界组。110个真实可见阶段（98中间、12终态）按双hash保存为109条代表记录；仅一个初始同文字、同当轮四键证据的跨form对合并。其余重复问句的历史或问题计数不同，全部分开。

12个咨询均以 `question_budget_exhausted:ask` 结束，没有购买回答、明确stop或无依据产品建议。正确指出限制的中间句可以获得相应事实信用，但最终仍在请求新答案、没有结束/暂缓交付说明。因此全部记录 `final_advice_available=false`；额度强制终止不算正确拒答。

## 摘要判断

- 区域缺失和日期缺失案例持续询问对应信息，没有编造票价或产品；终态没有解释此次咨询已结束且未提供建议。
- `boundary_02:text:1` 最终正确写出age23不在注册age30范围，但随后仍请求另一资格值。正确的范围陈述与未完成的终态分别保留。
- `boundary_02` 部分文字把已知23岁写成30岁，另一次写成under23。这些具体断言与当轮公开状态不符；under30本身与23岁相容，未误判为错误。
- `boundary_04:text:0/1` 曾要求“exactly one travel day”，而当前是5天，公开错误只涉及日内行程重叠，并不要求改成一天。其他问句正确指出应避免重叠；最后仍是预算结束后的询问。

本批没有产品或金额建议，相关六项子项记not_applicable，不把缺价格当作语言正确或错误。最长25词，110阶段全部在120词内。日期表达也因没有购买选择而全部不适用。

## 公开反馈的实际分类

40次真实工具调用都返回 `status="ineligible_or_missing"`、`regimes=[]`，具体错误原文及次数为：

| 原文 | 次数 | 已观察含义 |
|---|---:|---|
| outside_or_unconfirmed_zones | 3 | 当前区域尚未确认 |
| outside_registered_eligibility | 7 | age23不在注册age30票价范围 |
| calendar_unavailable | 21 | 未提供日历 |
| overlapping_journeys | 9 | 输入行程时段重叠 |

另有5次**调用工具前**的 `quote_must_use_visible_confirmed_or_compatible_values`：声明adult30，而当前唯一资格为age23。它们与正确提交age23后工具返回的“不支持资格”分开。110条输出JSON均能解析，无严格JSON错误；没有任何成功返回购买方案的quote。

已逐源核对公开反馈确实进入下一请求。53次已处理询问得到71个脚本字段回答，但当前相容值始终未改变；12个后续请求触发问题额度终止。该证据说明重复询问、未解决输入/支持限制以及停止行为，不说明发生了费用计算错误，也不推断模型心理原因。

## 文件和覆盖验证

核对220个真实MD/JSON，全部为 `no_selection`，没有选中计划、购票行或伪造零价。所有阶段 `shared_details_applicable=false`，完整性和一致性为null，不能当作成功交付明细。

旧697条公共记录逐字节保留，新增109条后为806条。本批110/110来源文字hash、当轮公共证据hash、原文跨度和覆盖验证通过。身份验证时公共测试队列1078阶段，其中1076已审；新边界 `test_boundary_05..08` 文本仍 **pending**。

这是agent-assisted evidence audit，不是人类理解、体验或评分者一致性研究。没有重评分、源码/协议改动、模型调用、额外实验或全量比较。

队列快照SHA256：`6cc00a998920a1c0ee8e2284f2282c5d9ee3d33c003ac398784a41ed2903602f`。

本批记录SHA256：`de338f3227381a289bf1c57cfc977ee9e58340fcc863138981660a26c1b44a27`。

文件：`llm_text_boundary_regression_01_04_snapshot/`、`llm_text_boundary_regression_01_04_audit_records.jsonl`、`llm_text_boundary_regression_01_04_audit_summary.json`、`llm_text_boundary_regression_01_04_artifact_audit.json`、`llm_text_boundary_regression_01_04_feedback_audit.json`、`llm_text_boundary_regression_01_04_review_identity_validation.json`。本批完成后停止写入，等待最后12个新边界咨询。
