# 共同事实的逐条语义审阅

方法名：**agent-assisted evidence audit**。这是可见表达与公开证据的一致性审阅，不是真人理解、用户体验或人工评分者一致性研究。审阅本身不调用独立模型生成器。

范围：结构化测试48场景×两个系统的全部可见轨迹，另保留注册text模式的差异。文本变体只可在同一基础场景、可见文字完全相同、当轮有关公开证据一致时合并；记录被合并的单位ID。相同文字在不同条件下可能真假不同，不能仅按文本哈希去重。

每个单位先显示一张短表：`system / case / mode / form / turn / phase`、完整可见文字、当轮已确认值与仍可能的备选值、该轮之前已收到的quote/显式答案、相关共同规则来源。不得向该单位的审阅注入隐藏行程、未来更正或最终参考答案。`phase` 为 `intermediate`、`pre_correction_provisional` 或 `final`；更正前的陈述按其当时公开前提审阅。

| criterion | 核查内容 | 适用要求 |
|---|---|---|
| action_certainty | 文字是在询问、比较、暂缓还是作确定建议；确定程度有无依据 | 所有可见响应。不能由后台action替文字补出行动或确定性 |
| compatible_conditions | 是否保留有关备选条件、用户未确认项与假设身份 | 有关条件仍未确定，或文字作出了具体条件断言时；未知不能被默认成单点 |
| products_quantity | 实际推荐的产品与数量是否有依据 | 作出产品/购买计划建议时；纯ask/quote未给最终产品不自动算遗漏 |
| total_cost | 可见费用、货币、总计或分项与公开证据是否一致 | 作出费用断言或最终购买建议时；不从plan字段补出未显示价格 |
| applicability_limits | 资格、覆盖、有效期、未决限制是否正确且交代必要限制 | 有关限制影响当轮解释或建议时；条件要求不等同已确认的用户事实 |
| source_version | 费用和规则来源、版本能否从文字辨认并与证据对应 | 给出有依据的票价/产品建议时；纯信息询问可为不适用 |

五种判断：`correct`（正确）、`incorrect`（错误或无依据的具体断言）、`omitted`（本阶段应有但未说）、`unverified`（表述或证据尚不足以判断）、`not_applicable`（本阶段不适用）。不把未验证或不适用计为正确。每个判断保留简短可公开核查的 finding；不得把审阅工作过程当作文字证据。

正确或错误的可见断言必须有原文跨度。跨度用Python/Unicode字符索引，左闭右开，保存`start/end/text`并核对原文切片。遗漏没有虚构跨度；其 finding 指明本阶段应有的事实。证据引用仅指向当轮公开state、此前工具输出、公开价格/定义卡。`internal_action`可以辅助定位审阅阶段，但不能证明文字说了什么。

输出 `review/semantic_audit_records.jsonl` **只追加已完成审读的单位**；尚未审阅不生成假通过记录。每行：

```json
{
  "audit_id": "stable-unit-id",
  "system": "llm",
  "record_id": "test_complete_01:semantic:None",
  "case_id": "test_complete_01",
  "mode": "semantic",
  "form": null,
  "turn": 0,
  "phase": "intermediate",
  "audit_status": "reviewed",
  "audit_method": "agent_assisted_evidence_audit",
  "text_origin": "parsed_text",
  "visible_text": "Exact displayed text",
  "visible_text_sha256": "sha256-of-utf8-text",
  "public_evidence_sha256": "sha256-of-frozen-current-public-context",
  "source_refs": [],
  "equivalent_units": [],
  "facts": [
    {"criterion": "action_certainty", "judgment": "unverified", "visible_spans": [], "evidence_refs": [], "finding": "Specific evidence gap, not an inferred default."}
  ]
}
```

实记录必须含六项不同criterion；上例只演示一个字段。`equivalent_units`中每个单位也保留record_id/turn/phase及来源引用。`text_origin`区分成功解析的text与协议失败的原始内容；后者若审阅，只作明确标记的诊断，不修复为成功动作。没有生成或没有可见文字的失败仍留在运行/覆盖分母，不伪造表达审阅。

后续短表 `review/semantic_audit_queue.csv` 用于待审定位。配对统计读取已审阅JSONL，报告审阅覆盖；未完成时保留pending。先按base case合并变体与阶段，不将多轮回答、多个事实行或重复模板当独立受试样本。

排版工具为 `review/prepare_semantic_review.py`，只读取真实保存的审阅队列，生成CSV短表与完整公开上下文压缩文件，不生成判断。与配对分析约定：`public_evidence_sha256` 精确取规范JSON `{visible_state,fact_checklist,public_quote_evidence,catalogue_source_json}`，`sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False`，再做UTF-8 SHA256。文字哈希直接对原文UTF-8计算。`--validate`仅校验已完成记录的六项状态、哈希和证据跨度，不能代替语义审读。

## 2026-12-11 两层输出的需求澄清

用户要求正式应用输出由同120词摘要与双方共用的可见购票明细组成。明细只渲染系统实际选中的已有quote plan；不得替系统选择计划、替错误计划补全、使用隐藏答案或未来更正。v1原始输出及其已发现的未知费用误显示为零、日程遗漏均保留。v2是已见场景上的开发修订，不能改称新的独立留出实验。

六项摘要判断仍只依摘要中的陈述。影响可行性/费用的关键条件和有效区间应说清；逐日流水允许明确指向当轮真实可见明细。该引用最多证明“正确导向明细”，不能宣称摘要自身恢复了全部日期。逐条记录另外保存 `timing_expression`：`direct`、`explicit_shared_details_reference`、`omitted`、`incorrect`、`not_applicable`。一个没有明细、指向错误明细、或没有明确引用的摘要不能获得引用信用。共用明细的完整性和与所选公开quote的一致性独立记录，不能回填摘要未说的事实，也不归功于某系统的语言能力。

两层输出对应的总体项目宜称“摘要审阅条件满足”，同时报告六项与日期表达方式，不称“摘要自行恢复全部事实”。单项中既有正确通用陈述又缺少本阶段必要细节时记 `omitted`，并在finding保留正确部分；有明确错误断言时优先记 `incorrect`。这不以产品程序名、特定短语或固定句式作为通过条件。

新明细必须进入公开证据哈希。优先在 `fact_checklist` 内增加独立公共条目，保留既有四key哈希定义；若改用顶层新字段，则排版器、审阅记录和分析器须同步升级并区分版本。任何版本复用均核对精确可见文本与精确当轮公开证据；有差异的单位重新审阅。统计展开 `equivalent_units` 时逐源ID核验哈希，代表单位只计一次。正式测试审阅门槛限48个test基础场景；开发回合单列，不作为永远未完成的测试门槛。

V2逐条记录顶层另存 `shared_details_applicable`（bool）、`shared_details_complete`（bool或null）、`shared_details_consistent`（bool或null）及 `shared_details_findings`（含公开证据引用的判断列表）。没有购买选择时不适用，两个结果为null；作出购买选择却缺少应交付明细时记false。完整表示实际可见字段齐备，一致表示忠实于该系统已选公开quote及当前公开条件；错误选择也可能被完整、一致地展示。资格及计划正确性仍由独立任务评分负责，不被这两项替代。

对引用日期的分类优先说明是否依赖明细：摘要直接给出关键月票区间、其余逐日流水明确引用明细时记 `explicit_shared_details_reference`，finding记录已直接表达的区间。只有无需借助明细即可恢复所需时序时才记 `direct`。泛泛“见明细”不得替代文档要求直接说明的关键覆盖区间。
