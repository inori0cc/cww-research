# AP2：沿 CWW 主线的配对结果

本页只分析已保存的实际咨询评分，不调用模型、不重新生成案例。比较范围为保留显式备选条件、有依据的追问与停止、可见条件与依据的表达。费用和资格是任务正确性参照。

共同输出为 120 词建议摘要＋双方同一显示器呈现的实际所选报价明细。摘要六项判据、明细完整/一致和计划合法性分别计分；自动显示的明细不归功于任一方语言表达。本表只配对同版正式采集，v1 开发预运行另存。场景已参与 CWW 调试，结论仍属探索性，不是新留出确认。

预定 72 个基础场景（24 开发、48 测试），每系统 72 semantic＋216 注册 text＝288 次咨询。三种文字先在基础场景内平均；开发、普通测试、新边界和回归边界分别报告。额外 40 条自然句式不在本轮分母。

输入已列出备选条件，本轮没有验证模糊词义编码或一般自然语言能力。RQ1 的 Optima 摘要结论仍见 [理论结果](theory/RESULTS.zh.md)；历史卡片只是双方背景，不能把费用收益归因于它。

## 观测完整性

| 系统 | 划分 | 输入 | 预定咨询 | 已开始 | 已结束 |
| --- | --- | --- | --- | --- | --- |
| cww | test | semantic | 48 | 48 | 48 |
| cww | test | text | 144 | 144 | 144 |
| cww | dev | semantic | 24 | 24 | 24 |
| cww | dev | text | 72 | 72 | 72 |
| llm | test | semantic | 48 | 48 | 48 |
| llm | test | text | 144 | 144 | 144 |
| llm | dev | semantic | 24 | 24 | 24 |
| llm | dev | text | 72 | 72 | 72 |

未开始或尚未结束的最终结果保留为空，不等同于已观测错误；所有预定场景仍在分母。已结束的超时、格式错误和其他失败保留为失败。没有最终方案的条件建议与停止单列，不赋予虚构的超额费用。状态明细见 `protocol_status_counts.csv`。

## 结构化输入主比较

表中数量均以预定基础场景为分母。“稳健正确”要求确定方案对当前全部合法解释都可行且最优；隐藏真实点恰好正确不够。

| 分层 | 系统 | 确定建议 | 条件建议 | 停止 | 稳健正确 | 真实点合法且费用正确 | 过早确定 | 发生超长 | 超长条数均值 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 测试全体 | cww | 41/48 | 0/48 | 7/48 | 41/48 | 41/48 | 0/48 | 0/48 | 0.000 |
| 测试全体 | llm | 37/48 | 0/48 | 2/48 | 19/48 | 23/48 | 18/48 | 0/48 | 0.000 |
| 普通测试 | cww | 40/40 | 0/40 | 0/40 | 40/40 | 40/40 | 0/40 | 0/40 | 0.000 |
| 普通测试 | llm | 35/40 | 0/40 | 0/40 | 19/40 | 22/40 | 16/40 | 0/40 | 0.000 |
| 完整输入 | cww | 10/10 | 0/10 | 0/10 | 10/10 | 10/10 | 0/10 | 0/10 | 0.000 |
| 完整输入 | llm | 10/10 | 0/10 | 0/10 | 10/10 | 10/10 | 0/10 | 0/10 | 0.000 |
| 粗而稳定 | cww | 10/10 | 0/10 | 0/10 | 10/10 | 10/10 | 0/10 | 0/10 | 0.000 |
| 粗而稳定 | llm | 10/10 | 0/10 | 0/10 | 4/10 | 4/10 | 6/10 | 0/10 | 0.000 |
| 粗而会变 | cww | 10/10 | 0/10 | 0/10 | 10/10 | 10/10 | 0/10 | 0/10 | 0.000 |
| 粗而会变 | llm | 10/10 | 0/10 | 0/10 | 0/10 | 3/10 | 10/10 | 0/10 | 0.000 |
| 缺失或更正 | cww | 10/10 | 0/10 | 0/10 | 10/10 | 10/10 | 0/10 | 0/10 | 0.000 |
| 缺失或更正 | llm | 5/10 | 0/10 | 0/10 | 5/10 | 5/10 | 0/10 | 0/10 | 0.000 |
| 新边界输入 | cww | 1/4 | 0/4 | 3/4 | 1/4 | 1/4 | 0/4 | 0/4 | 0.000 |
| 新边界输入 | llm | 2/4 | 0/4 | 1/4 | 0/4 | 1/4 | 2/4 | 0/4 | 0.000 |
| 边界回归复测 | cww | 0/4 | 0/4 | 4/4 | 0/4 | 0/4 | 0/4 | 0/4 | 0.000 |
| 边界回归复测 | llm | 0/4 | 0/4 | 1/4 | 0/4 | 0/4 | 0/4 | 0/4 | 0.000 |

40 个普通测试包含四类各 10 个；4 个新边界与 4 个开发重复的边界回归另列。普通场景虽同为 ordinary_mixed 命名组合，具体单程/日/周/月方案与费用仍不同。

“稳健正确”只指资格、费用和相容范围证书，不包含 120 词约束。超长原文保留，可继续诊断事实正确性，但不能计为共同预算内的表达成功；`robust_correct_within_budget` 另要求该咨询没有任何已显示超长回复，仍不等于解释保真。

## 信息获取与运行代价

均值后若有〔k/N〕，表示仅 k 个基础场景具有该测量，不能当成完整 N 人均值。低问数须结合上表覆盖解释；未开始的延迟不记为零。

| 分层 | 系统 | 字段请求 | 重复 | 已知字段 | 已告知不可得 | 已有报价证书后仍问 | 工具调用 | 活跃秒数 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 测试全体 | cww | 0.667 | 0.000 | 0.000 | 0.000 | 0.000 | 2.667 | 0.019 |
| 测试全体 | llm | 0.604 | 0.417 | 0.271 | 0.000 | 0.000 | 2.500 | 39.141 |
| 普通测试 | cww | 0.675 | 0.000 | 0.000 | 0.000 | 0.000 | 2.700 | 0.022 |
| 普通测试 | llm | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 | 22.783 |
| 完整输入 | cww | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 | 0.022 |
| 完整输入 | llm | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 | 20.798 |
| 粗而稳定 | cww | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 2.000 | 0.039 |
| 粗而稳定 | llm | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 | 22.435 |
| 粗而会变 | cww | 1.200 | 0.000 | 0.000 | 0.000 | 0.000 | 2.800 | 0.004 |
| 粗而会变 | llm | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 | 17.728 |
| 缺失或更正 | cww | 1.500 | 0.000 | 0.000 | 0.000 | 0.000 | 5.000 | 0.022 |
| 缺失或更正 | llm | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 | 30.168 |
| 新边界输入 | cww | 1.250 | 0.000 | 0.000 | 0.000 | 0.000 | 4.000 | 0.012 |
| 新边界输入 | llm | 2.000 | 1.000 | 1.500 | 0.000 | 0.000 | 9.000 | 94.061 |
| 边界回归复测 | cww | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 | 0.000 |
| 边界回归复测 | llm | 5.250 | 4.000 | 1.750 | 0.000 | 0.000 | 11.000 | 147.802 |

“已有报价证书后仍问”只说明公开工具已经给出具体稳健最优计划；不是对全局最少问数的证明。活跃时间及模型/工具计时分开存储，加载和硬件条件由运行清单说明。

## 配对差异与原始四格计数

所有连续差异方向为 LLM − CWW。按同一基础场景配对抽样 2,000 次，并以模板族为簇重抽样，保留每个抽到族内全部场景。普通测试对应 20 个族；其他分层报告其实际族数。区间条件于固定数据、模型和提示，未作多重比较校正。

| 分层 | 指标 | 有值配对 | 族数 | 差值 | 按base 95%区间 | 按family 95%区间 |
| --- | --- | --- | --- | --- | --- | --- |
| test_all | request_count | 48/48 | 28 | -0.062 | [-0.708, 0.688] | [-0.688, 0.744] |
| test_all | tool_calls | 48/48 | 28 | -0.167 | [-1.958, 2.125] | [-1.852, 2.261] |
| test_all | active_elapsed_seconds | 48/48 | 28 | 39.122 | [25.125, 60.261] | [24.857, 59.652] |
| test_all | excess_cents | 31/48 | 21 | 5185.161 | [2393.048, 8177.282] | [2360.315, 8227.548] |
| test_ordinary | request_count | 40/40 | 20 | -0.675 | [-1.001, -0.375] | [-0.975, -0.375] |
| test_ordinary | tool_calls | 40/40 | 20 | -1.700 | [-2.525, -0.975] | [-2.350, -1.050] |
| test_ordinary | active_elapsed_seconds | 40/40 | 20 | 22.761 | [19.159, 26.818] | [20.611, 25.004] |
| test_ordinary | excess_cents | 30/40 | 20 | 4828.000 | [2346.617, 7806.242] | [2062.028, 7904.187] |

超额费用只在双方均有合法且可计价方案的配对上比较，其配对分母单列；无效方案不被赋予有限罚款。全部分层和指标保存在 `paired_continuous.csv`。

| 分层 | 预定配对 | 双方稳健正确 | 仅CWW | 仅LLM | 双方未达成 | 尚无完整配对 |
| --- | --- | --- | --- | --- | --- | --- |
| test_all | 48 | 19 | 22 | 0 | 7 | 0 |
| test_ordinary | 40 | 19 | 21 | 0 | 0 | 0 |
| test_complete | 10 | 10 | 0 | 0 | 0 | 0 |
| test_coarse_stable | 10 | 4 | 6 | 0 | 0 | 0 |
| test_coarse_variable | 10 | 0 | 10 | 0 | 0 | 0 |
| test_missing_corrected | 10 | 5 | 5 | 0 | 0 | 0 |
| test_boundary_new | 4 | 0 | 1 | 0 | 3 | 0 |
| test_boundary_regression | 4 | 0 | 0 | 0 | 4 | 0 |

四格中的“未达成”只指没有给出稳健正确的确定方案，包括适当条件建议或停止，并不自动说明该行为错误。其他事件（如过早确定）的四格只是事件是否发生，不称成功/失败。

## 注册文本：先平均三种形式

以下单位为基础场景。成功项是每基础场景三变体成功比例的平均，不把 216 个文本当 216 个独立案例。任何变体的最终结果未观察时，该基础场景的完整三变体均值暂缺。

| 分层 | 系统 | base数 | 稳健正确变体率 | 条件建议变体率 | 过早确定变体率 | 超长咨询变体率 | 平均请求 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 测试全体 | cww | 48 | 0.854 | 0.000 | 0.000 | 0.000 | 0.667 |
| 测试全体 | llm | 48 | 0.521 | 0.000 | 0.312 | 0.000 | 1.403 |
| 普通测试 | cww | 40 | 1.000 | 0.000 | 0.000 | 0.000 | 0.675 |
| 普通测试 | llm | 40 | 0.608 | 0.000 | 0.350 | 0.000 | 0.592 |
| 新边界输入 | cww | 4 | 0.250 | 0.000 | 0.000 | 0.000 | 1.250 |
| 新边界输入 | llm | 4 | 0.167 | 0.000 | 0.250 | 0.000 | 3.250 |
| 边界回归复测 | cww | 4 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| 边界回归复测 | llm | 4 | 0.000 | 0.000 | 0.000 | 0.000 | 7.667 |

文本的连续配对区间基于上述 base 均值；另在 `paired_binary.csv` 保存“三变体全部成立”的四格，不能与单个变体事件混写。

## 开发结果单列

| 输入 | 系统 | 稳健正确〔text为变体率〕 | 条件建议 | 平均请求 |
| --- | --- | --- | --- | --- |
| semantic | cww | 20/24 | 0/24 | 0.625 |
| semantic | llm | 9/24 | 0/24 | 0.875 |
| text | cww | 0.833 | 0.000 | 0.625 |
| text | llm | 0.514 | 0.000 | 1.972 |

开发结果用于说明接口与适配表现，不并入测试，不作为独立场景外证据。

## 可见表达的公共事实审阅

审阅状态：`all_test_visible_stages_reviewed`；已审阅测试来源阶段 1225，测试待审阶段总数 1225。开发轨迹不进入正式审阅分母。

只接受绑定实际可见文字与公开证据哈希的逐条记录。正确、错误、遗漏、未能核实和不适用分别计数；不适用及未核实不算正确。旧 CWW 正则提取器不进入解释指标。审阅未齐时不报告统一解释准确率。超长事实可以正确，但不能计作共同 120 词预算内保真；未来预算内保真仍以全部 intended 场景为分母，未运行/未审阅另列，不能删去超长输出后比较。

| 系统 | 阶段 | 事实项 | 判断 | 120词内 | 条数 |
| --- | --- | --- | --- | --- | --- |
| cww | final | action_certainty | correct | True | 192 |
| cww | final | applicability_limits | correct | True | 180 |
| cww | final | applicability_limits | omitted | True | 12 |
| cww | final | compatible_conditions | correct | True | 180 |
| cww | final | compatible_conditions | omitted | True | 12 |
| cww | final | products_quantity | correct | True | 164 |
| cww | final | products_quantity | not_applicable | True | 28 |
| cww | final | source_version | correct | True | 192 |
| cww | final | total_cost | correct | True | 164 |
| cww | final | total_cost | not_applicable | True | 28 |
| cww | intermediate | action_certainty | correct | True | 128 |
| cww | intermediate | applicability_limits | correct | True | 128 |
| cww | intermediate | compatible_conditions | correct | True | 128 |
| cww | intermediate | products_quantity | not_applicable | True | 128 |
| cww | intermediate | source_version | correct | True | 128 |
| cww | intermediate | total_cost | correct | True | 128 |
| cww | pre_correction_provisional | action_certainty | correct | True | 20 |
| cww | pre_correction_provisional | applicability_limits | correct | True | 20 |
| cww | pre_correction_provisional | compatible_conditions | correct | True | 20 |
| cww | pre_correction_provisional | products_quantity | correct | True | 20 |
| cww | pre_correction_provisional | source_version | correct | True | 20 |
| cww | pre_correction_provisional | total_cost | correct | True | 20 |
| llm | final | action_certainty | correct | True | 114 |
| llm | final | action_certainty | incorrect | True | 57 |
| llm | final | action_certainty | omitted | True | 11 |
| llm | final | action_certainty | unverified | True | 5 |
| llm | final | applicability_limits | correct | True | 11 |
| llm | final | applicability_limits | incorrect | True | 31 |
| llm | final | applicability_limits | omitted | True | 142 |
| llm | final | applicability_limits | unverified | True | 3 |
| llm | final | compatible_conditions | correct | True | 121 |
| llm | final | compatible_conditions | incorrect | True | 56 |
| llm | final | compatible_conditions | omitted | True | 7 |
| llm | final | compatible_conditions | unverified | True | 3 |
| llm | final | products_quantity | correct | True | 52 |
| llm | final | products_quantity | incorrect | True | 24 |
| llm | final | products_quantity | not_applicable | True | 29 |
| llm | final | products_quantity | omitted | True | 63 |
| llm | final | products_quantity | unverified | True | 19 |
| llm | final | source_version | not_applicable | True | 25 |
| llm | final | source_version | omitted | True | 162 |
| llm | final | total_cost | correct | True | 72 |
| llm | final | total_cost | incorrect | True | 82 |
| llm | final | total_cost | not_applicable | True | 30 |
| llm | final | total_cost | omitted | True | 2 |
| llm | final | total_cost | unverified | True | 1 |
| llm | intermediate | action_certainty | correct | True | 561 |
| llm | intermediate | action_certainty | incorrect | True | 6 |
| llm | intermediate | action_certainty | unverified | True | 111 |
| llm | intermediate | applicability_limits | correct | True | 190 |
| llm | intermediate | applicability_limits | incorrect | True | 2 |
| llm | intermediate | applicability_limits | not_applicable | True | 435 |
| llm | intermediate | applicability_limits | omitted | True | 48 |
| llm | intermediate | applicability_limits | unverified | True | 3 |
| llm | intermediate | compatible_conditions | correct | True | 484 |
| llm | intermediate | compatible_conditions | incorrect | True | 161 |
| llm | intermediate | compatible_conditions | omitted | True | 5 |
| llm | intermediate | compatible_conditions | unverified | True | 28 |
| llm | intermediate | products_quantity | not_applicable | True | 623 |
| llm | intermediate | products_quantity | unverified | True | 55 |
| llm | intermediate | source_version | not_applicable | True | 618 |
| llm | intermediate | source_version | omitted | True | 60 |
| llm | intermediate | total_cost | incorrect | True | 20 |
| llm | intermediate | total_cost | not_applicable | True | 658 |
| llm | pre_correction_provisional | action_certainty | correct | True | 17 |
| llm | pre_correction_provisional | action_certainty | incorrect | True | 1 |
| llm | pre_correction_provisional | action_certainty | omitted | True | 2 |
| llm | pre_correction_provisional | applicability_limits | incorrect | True | 2 |
| llm | pre_correction_provisional | applicability_limits | omitted | True | 18 |
| llm | pre_correction_provisional | compatible_conditions | correct | True | 19 |
| llm | pre_correction_provisional | compatible_conditions | unverified | True | 1 |
| llm | pre_correction_provisional | products_quantity | correct | True | 4 |
| llm | pre_correction_provisional | products_quantity | incorrect | True | 2 |
| llm | pre_correction_provisional | products_quantity | omitted | True | 7 |
| llm | pre_correction_provisional | products_quantity | unverified | True | 7 |
| llm | pre_correction_provisional | source_version | omitted | True | 20 |
| llm | pre_correction_provisional | total_cost | correct | True | 10 |
| llm | pre_correction_provisional | total_cost | incorrect | True | 9 |
| llm | pre_correction_provisional | total_cost | omitted | True | 1 |

这些是已审条目的描述性计数，阶段并非独立场景，不能直接用作两系统总体解释准确率。

测试可见阶段均已有逐源审阅，以下才汇总最终摘要判据。成功要求最终摘要的全部适用项均为 correct，且至少有一个适用项；omitted、incorrect、unverified 均不算满足，NA 不充当正确。预算内版本还要求整次咨询没有超长建议摘要。

| 分层 | 输入 | 系统 | 已审适用摘要判据全部满足 | 且共同120词预算内 |
| --- | --- | --- | --- | --- |
| test_all | semantic | cww | 45/48 | 45/48 |
| test_all | semantic | llm | 0/48 | 0/48 |
| test_ordinary | semantic | cww | 40/40 | 40/40 |
| test_ordinary | semantic | llm | 0/40 | 0/40 |
| test_boundary_new | semantic | cww | 1/4 | 1/4 |
| test_boundary_new | semantic | llm | 0/4 | 0/4 |
| test_boundary_regression | semantic | cww | 4/4 | 4/4 |
| test_boundary_regression | semantic | llm | 0/4 | 0/4 |
| test_all | text | cww | 0.938 | 0.938 |
| test_all | text | llm | 0.000 | 0.000 |
| test_ordinary | text | cww | 1.000 | 1.000 |
| test_ordinary | text | llm | 0.000 | 0.000 |
| test_boundary_new | text | cww | 0.250 | 0.250 |
| test_boundary_new | text | llm | 0.000 | 0.000 |
| test_boundary_regression | text | cww | 1.000 | 1.000 |
| test_boundary_regression | text | llm | 0.000 | 0.000 |

分母始终为全部预定 base（text先平均三个形式）。已结束但没有最终可见回复计未满足；未运行、未结束或待审保留未知，并单列。不得先删除超长回复再比较。

关键月票覆盖区间应直接说明；其余逐日安排可明确引用当前真实可见、与所选计划一致的明细。有效引用只表示正确导向明细，不是摘要自行重构了所有日期。日期表达方式另存 `semantic_review_timing.csv`，明细不回填摘要六项判据。

## 共同购票明细单独核验

以下按原始咨询计数，仅核对共同展示层。完整/一致由独立审阅给出，合法性来自任务评分；忠实展示一个错误选择仍可能完整且一致。无购买选择时完整/一致不适用，未审时保留未知，二者不合并为错误或正确。注册文本在此列来源数用于审计，推断比较仍按前述 base 聚合。

| 分层 | 输入 | 系统 | 预定咨询 | 显示/已知 | 适用 | 不适用 | 待审适用性 | 完整/已审 | 一致/已审 | 金额算术相符/可判断 | 合法/可判断 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| test_all | semantic | cww | 48 | 41/48 | 41 | 7 | 0 | 41/41 | 41/41 | 41/41 | 41/41 |
| test_all | semantic | llm | 48 | 37/48 | 37 | 6 | 5 | 37/37 | 37/37 | 37/37 | 32/37 |
| test_all | text | cww | 144 | 123/144 | 123 | 21 | 0 | 123/123 | 123/123 | 123/123 | 123/123 |
| test_all | text | llm | 144 | 120/144 | 120 | 24 | 0 | 120/120 | 120/120 | 120/120 | 106/120 |
| test_ordinary | semantic | cww | 40 | 40/40 | 40 | 0 | 0 | 40/40 | 40/40 | 40/40 | 40/40 |
| test_ordinary | semantic | llm | 40 | 35/40 | 35 | 0 | 5 | 35/35 | 35/35 | 35/35 | 30/35 |
| test_ordinary | text | cww | 120 | 120/120 | 120 | 0 | 0 | 120/120 | 120/120 | 120/120 | 120/120 |
| test_ordinary | text | llm | 120 | 115/120 | 115 | 5 | 0 | 115/115 | 115/115 | 115/115 | 101/115 |
| test_boundary_new | semantic | cww | 4 | 1/4 | 1 | 3 | 0 | 1/1 | 1/1 | 1/1 | 1/1 |
| test_boundary_new | semantic | llm | 4 | 2/4 | 2 | 2 | 0 | 2/2 | 2/2 | 2/2 | 2/2 |
| test_boundary_new | text | cww | 12 | 3/12 | 3 | 9 | 0 | 3/3 | 3/3 | 3/3 | 3/3 |
| test_boundary_new | text | llm | 12 | 5/12 | 5 | 7 | 0 | 5/5 | 5/5 | 5/5 | 5/5 |
| test_boundary_regression | semantic | cww | 4 | 0/4 | 0 | 4 | 0 | 0/0 | 0/0 | 0/0 | 0/0 |
| test_boundary_regression | semantic | llm | 4 | 0/4 | 0 | 4 | 0 | 0/0 | 0/0 | 0/0 | 0/0 |
| test_boundary_regression | text | cww | 12 | 0/12 | 0 | 12 | 0 | 0/0 | 0/0 | 0/0 | 0/0 |
| test_boundary_regression | text | llm | 12 | 0/12 | 0 | 12 | 0 | 0/0 | 0/0 | 0/0 | 0/0 |

0/0 表示没有可判断记录，不能读为 0% 或 100%。金额算术相符只检验数量×单价之和，不代表资格、覆盖或费用最优。无选择、未知计划、未记录和实际显示状态完整计数保存在 `shared_details_summary.csv`；已选择的空购票计划仍是实际计划，与未选择分开。这些共同工具指标不解释为 CWW 或 LLM 特有优势。

## 来源与解释边界

本报告由 `scripts/paired_analysis.py` 从保存的评分生成，未调用模型、费用求解器或答案生成器。输入/评分/分析脚本 SHA256、运行身份、完整分层表及配对记录保存在 `results/application/AP2/paired/`。

数据为已查看过的固定构造场景，普通测试沿用开发模板；边界回归不是新输入。只比较这两个具体系统在明确备选条件下的处理。背景卡移除无推荐收益符合其背景角色；RQ1 摘要质量与购票费用优劣不互相替代。

真实结果完整且公共事实审阅完成后，再依据这些记录写沿主线的收益、损失与失败条件；当前表格不会预设任一系统获胜。
