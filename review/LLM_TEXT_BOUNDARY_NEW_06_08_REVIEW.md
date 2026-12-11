# AP2-v2：最后文本批06–08及全量审阅闭合

本批仅审 `test_boundary_06..08` 的text form0/1/2，共9条咨询、50个真实阶段：41个中间阶段、9个终态。新增50条代表记录，公共记录905→955，旧905条逐字节保留。六项仍按当轮公开状态、此前工具结果和真实文字判断；不使用后续答案或隐藏行程修正早期表述。

本批5个终态为购买回答，4个为 `question_budget_exhausted:ask`，后者没有被记为完整建议或正确拒答。boundary06三个形式都保留了实际终止询问；boundary07 form2的日期请求也因额度结束，未产生最终购买建议。

公开反馈核对了全部50个阶段与41次后续请求收到的上一轮回复。14次真实工具调用中，9次返回 `tariff_source_missing`，5次返回计划；另11次在工具调用前因 `quote_must_use_visible_confirmed_or_compatible_values` 被拒绝。后者包括替换不可用资格、拼接枚举字符串、错误区域，以及把 `hypothetical` 当成日历值；JSON均可解析。16次实际问答提供29个字段回复，其中5次日历回复为null。接口拒绝、来源缺失和额度终止分别保存，未推断模型心理原因。

可定位的摘要判断：

- boundary07 form0/1仍存在1日或20日两种相容日历。form0收到null后仍按1日给出确定建议；两者选中的真实方案都是两张全价单程票、CHF6.00。form0票数和费用分别保留correct；form1把CHF3.00/6.00写成CHF30.00/60.00，费用incorrect。
- boundary08 form0/2在公开问答后才确认1日、zone10、quick return和adult30；其后选中一张CHF3.00全价单程票。后续确认没有用于修正两者初始的年龄假设。
- boundary08 form1未澄清任何字段，选中20日假设下的20张全价单程票、CHF60.00，却写CHF30.00每天、合计CHF600.00，并把quick-return行程跨度45分钟写成票的有效期；公开单程票有效期为60分钟。其未决条件、金额和效期分别记错。
- boundary08 form2正确报出全价单程CHF3.00、优惠单程单位价CHF2.30，但未说明优惠方案首次购买还需CHF190.00半价卡、总支出CHF192.30。实际全价方案的最优性有quote支持；仅凭摘要中3.00与2.30又说全价更便宜，其比较口径不清，action_certainty保留unverified。没有把遗漏先决条件夸大成明确声称免购半价卡。

独立核验100个真实MD/JSON文件、5个选中计划展示及26行购票明细。展示均忠实保留实际选择、数量、日期、有效时段、费用、来源及未确认假设；选择或摘要错误没有被移到忠实展示上。其余45阶段为no_selection，shared complete/consistent为null。摘要最长42词，均在120词以内；时间表达为omitted4、incorrect1、not_applicable45。明细没有补摘要六项。

## 全量来源覆盖

冻结 `scripts/paired_analysis.py::semantic_review_summary` 返回 `all_test_visible_stages_reviewed`、`review_complete=true`。双方共384条测试咨询，各192条，覆盖48个基础案例的1个semantic输入及3个text形式。1,225个真实阶段全部审阅：CWW340，LLM885。公共文件有955条代表记录；逐源文字SHA、当轮公共证据SHA、原文跨度和元数据均通过验证，无漏审、重复或未知来源。开发阶段排除。

LLM的missing_corrected01/03/05/07/09 semantic咨询以protocol_failure完成，没有可解析阶段；未编造审阅行，5条仍保留在384条咨询分母中。全量完成JSON逐咨询列出覆盖状态，不输出完整主比较或配对效应。

本项是agent-assisted evidence audit，不是人类用户研究或评分者一致性实验。覆盖完成不说明摘要都正确；incorrect、omitted、unverified均如实保留。未调用模型、重评分、运行新实验，未改分析脚本、协议或源码。

文件：`llm_text_boundary_new_06_08_snapshot/`、`llm_text_boundary_new_06_08_audit_records.jsonl`、`llm_text_boundary_new_06_08_audit_summary.json`、`llm_text_boundary_new_06_08_artifact_audit.json`、`llm_text_boundary_new_06_08_feedback_audit.json`、`llm_text_boundary_new_06_08_review_identity_validation.json`。全量闭合：`ALL_TEST_SEMANTIC_REVIEW_COMPLETE.json`。

本批快照SHA256：`488fda56f804fe91669a2936599ae2081cd920b63d19b6ed16c0517222d472ac`。
本批记录SHA256：`14ab047607505cf4ba6f2e97085cbffd455f81a73ebffbe07a185e0632532197`。
全量公共记录SHA256：`081f8f24521103c238ed26b5e639ea4585734e1d271fa97c12d61d086c06d457`。
冻结分析脚本SHA256：`ef196502c19887910ae7fd9c1633e45dcbadd4470740f9f264d14d0121f6a226`。

全部审阅工作完成后停止写入；后续配对统计交由root另行安排。
