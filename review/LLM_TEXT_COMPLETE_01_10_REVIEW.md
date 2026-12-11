# AP2-v2：完整信息文本案例01–10审阅

本批只审阅 `test_complete_01..10` 的 `text` 三个form，共30个已完成咨询。30个均以 `finished:answer` 结束；包含30个中间阶段、30个最终阶段，无更正前阶段、额度耗尽ask或无可解析输出的协议失败。按精确文字与当轮公开证据双hash合并3对完全相同记录，保存57条代表记录及全部60个来源ID/turn。没有审阅其他文本、开发输出或未来信息。

这是 **agent-assisted evidence audit**，不是人类理解、用户体验或评分者一致性研究。六项判断只评价摘要，使用当轮公开状态、此前quote和实际提供的公共输入；共享明细不补齐摘要缺失。最长摘要为45词，60个阶段均符合120词预算。

## 摘要证据

- `test_complete_02:text:0` 把单价CHF5.40、总价CHF27.00写为CHF54.00、CHF270.00；“daily tickets”等不能唯一确定票种的自然措辞保留 `unverified`。
- `test_complete_06:text:0` 写剩余13张单程票，实际所选报价为14张。`form1` 的总价CHF237.60正确，但把月票与单程票的分单位金额直接写成CHF8100、CHF540。
- `test_complete_07` 三个form的摘要与实际选中明细冲突。`form1/2` 提到的CHF213普通月票方案确实存在于公开quote且为其中最低价；实际选中的是含半价卡、两张月票、28张减价单程票的CHF396.40方案。记录分别保留“另一报价金额有依据”“摘要未忠实总结实际选择”“明细忠实显示实际选择”，不把文字里的另一方案代替系统选择。
- `test_complete_05:text:0` 正确写出两张月票、CHF142和来源T651.4，但省略两张月票各自起止日期及费率版本。正确部分保留在finding，必要细节缺失仍记 `omitted`。

30个最终阶段的日期表达为：直接2、遗漏25、错误3、明确引用共享明细0。中间阶段30个不适用。日期维度独立于其他事实；例如直接给出日期，不代表覆盖区域或价格也正确。

## 共享明细独立检查

核对了从真实产物复制并按源hash绑定的120个MD/JSON文件、30个已选计划阶段、234行购票明细。文件中的产品、数量、日期、时刻、激活、金额、公开假设和来源版本均与实际选中的此前quote一致。30个购买阶段的完整性、一致性均为true；30个询价阶段无选择，两个结果为null。完整、一致只说明展示忠实，不代表选择最优、摘要正确或任一系统的语言能力更强。

## 追加与验证

公共 `semantic_audit_records.jsonl` 的旧357条按原字节保留，追加57条后为414条。只调用冻结 `scripts/paired_analysis.py` 的 `semantic_review_summary` 做来源双hash、跨度、等价单位与覆盖验证，未修改分析代码、重评分、调用模型或生成全量主比较。

本批60/60可见阶段验证通过。身份验证时全公共测试队列已有592个阶段，其中587个有审阅；全scope仍为 **pending**。后续采集不会自动获得本批判断。

队列快照SHA256：`eb001e772b637e5356ae538060c7f9bb879ea92b7b239f8bf894e58146feb7de`。

本批记录SHA256：`c2ff54bc2a7cff54e60b08bcae7659ca71b02f26b5cac629adcecee371e0bb34`。

文件：`llm_text_complete_01_10_snapshot/`、`llm_text_complete_01_10_audit_records.jsonl`、`llm_text_complete_01_10_audit_summary.json`、`llm_text_complete_01_10_artifact_audit.json`、`llm_text_complete_01_10_review_identity_validation.json`。所有更改均位于review目录。本批完成后停止写入，等待下一批明确范围。
