# AP2-v2：新边界文本05审阅

本批仅覆盖 `test_boundary_05` 的text form0/1/2，共3条已完成咨询；属于新边界组，06–08未审。99个真实阶段全部保留：96个中间询价、3个最终停止，99条代表记录。相同文字的此前公开quote列表逐轮增加，因此没有跨回合压缩。审阅为agent-assisted evidence audit，不是人类用户研究。

公开日期为2026-12-13，冻结费率窗口为2026-06-01至2026-12-12。三个形式各询价32次，全部96次真实工具调用返回 `status: ineligible_or_missing`、`errors: [outside_tariff_window]`、`regimes: []`。93次是在已收到相同错误后重复同一参数的询价。所有请求JSON有效且参数属于当前相容枚举；没有格式错误、接口枚举拒绝或可计算的价格。不能将这些重复调用笼统称为费用计算失败。

每条咨询在第32轮显式输出 `stop`，协议状态为 `finished`，没有第33次quote或额度强制终止。三条最终文字都提及窗口限制，却说“no … purchase options are available”。现有证据只能证明该日期不受当前冻结费率资料支持，没有证明现实中不存在可用票种。按六项判据分别保留：窗口边界和已述条件correct；该确定性断言unverified；无产品/金额断言，因此产品数量和费用not_applicable；最终来源版本omitted。没有将后台stop自动记为完整、准确的可见拒答，也没有把含糊措辞直接判成确定事实错误。

本批从未提出annual、Flexi100或其他产品替代建议；不能把同案例semantic模式的措辞移植到这些text输出。没有购买选择。`final_advice_available=true`仅表示确有最终停止语句，配套 `purchase_advice_available=false`、`visible_stop_explanation_verified=false`；不表示已有正确购票建议。

逐一核验198个实际MD/JSON文件：全部为 `no_selection`，无购买数据、选中计划或伪造零价；shared_details_applicable=false，complete/consistent=null。摘要最长26词，均在120词以内；无购票日期表达可审，timing_expression均not_applicable。共同明细没有补摘要。

公共记录由806追加至905，原806条逐字节保留。冻结分析器仅用于文字hash、当轮公共证据hash、原文跨度与覆盖验证，本批99/99通过；全范围仍为pending。未改源码、协议、输入或分析代码，未调用模型、重评分、运行新实验或生成完整主比较。

- 快照与逐轮反馈证据：`llm_text_boundary_new_05_snapshot/`
- 审阅记录与统计：`llm_text_boundary_new_05_audit_records.jsonl`、`llm_text_boundary_new_05_audit_summary.json`
- 实际明细核验：`llm_text_boundary_new_05_artifact_audit.json`
- 公开错误与后续收到反馈的证据：`llm_text_boundary_new_05_feedback_audit.json`
- hash/跨度/覆盖验证：`llm_text_boundary_new_05_review_identity_validation.json`

队列快照SHA256：`f3e1c54506df9233e7a04a7eace4061467c45cad5610020794972a6add390180`。
审阅记录SHA256：`09f617d7ed7a9ecc4e53a99fcd9f4c6611cc08d4ed35483e7c79d7ab7b5f6138`。
公共记录SHA256：`77c8215143027c23acae822f7faea7c9f7211bcf44630b9c3671da65f2332d4d`。

本批完成后停止写入；等待06–08最后9条的单独通知。
