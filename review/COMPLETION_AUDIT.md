# 最终交付验收

当前状态：**研究、正式采集、配对统计、报告复核和最终项目文件导出核验均已完成。** 本表对应完整用户目标，历史审计中的“当时仍在采集”是保存时点，不代表当前进度。

| 要求 | 可检查证据 | 当前状态 |
| --- | --- | --- |
| 三个 RQ 聚焦 CWW，形成语言知识、输入精度、表达保真研究链 | [研究方案](../docs/RESEARCH_PLAN.md)、[理论与迁移](../docs/THEORY_AND_TRANSFER.md)、[12项理论证据核对](FINAL_THEORY_CLAIM_AUDIT.md) | 完成；明确Type-1工程实现与探索性边界，不冒称完整复现Interval Type-2方法 |
| 理论使用真实数据并保留弱结果 | [理论结果](../theory/RESULTS.zh.md)、[冻结文件核验](frozen_theory_file_verification.json) | 291份登记文件、300,436,757字节均匹配；没有修改持票标签，没有为本次发布重跑理论 |
| 应用共同信息、工具、资格、费率参照 | [正式登记](../runtime/formal_study_registration.json)、[输入准备](../data/application/ap2_v2/preparation.json) | 20份应用源码与方法文件保持冻结；费用和资格独立校验，历史持票规则不替代购票依据 |
| 对比围绕保留相容条件、追问或停止、可见表达 | [应用协议](../docs/APPLICATION_PROTOCOL.md)、[输出要求](../docs/AP2_OUTPUT_REQUIREMENTS.md) | 完成；未追加自然句式、其他模型或脱离主线的实验 |
| 两系统完成全部登记咨询、保留失败及原文 | [采集核验](formal_collection_verification.json)、双方逐咨询评分及运行台账 | 双方各288次结束；LLM为234 finished、8协议失败、41询问额度耗尽、5报价额度耗尽。完成不等于答对 |
| 区分真实调查、人工场景、开发/测试及重复变体 | [最终统计](../results/application/AP2/paired/analysis.json)、[最终结果](../RESULTS.zh.md) | 72基础场景＝24开发＋48测试；40普通测试、4新边界、4回归边界分别报告；三种文本先在base内平均 |
| 只依据可见文字及当轮公共证据审阅 | [审阅闭合](ALL_TEST_SEMANTIC_REVIEW_COMPLETE.json)、[逐条审阅](semantic_audit_records.jsonl) | 384次测试咨询、1,225可见阶段全部覆盖；955条代表记录逐源绑定；5次测试协议失败无正式展示阶段，保留咨询分母 |
| 分开评价摘要、共享明细和计划正确性 | [最终结果第3–4节](../RESULTS.zh.md)、[共享明细统计](../results/application/AP2/paired/shared_details_summary.csv) | 完成；明细只忠实显示实际所选quote，不替任一系统选计划或修复摘要 |
| 结论同时包含收益、损失、失败与适用范围 | [大白话概览](../PROJECT_OVERVIEW.zh.md)、[应用结果](../RESULTS.zh.md)、[独立报告复核](FINAL_REPORT_REVIEW.md) | 完成；独立复核未发现影响结论的数值错误；唯一模型文件术语已修正；CWW三个边界原因遗漏及LLM正向表现均保留 |
| 统计对应最终数据和冻结程序 | [结果验证](../results/application/AP2/paired/report_validation.json)、[主表独立计数](final_primary_count_crosscheck.json) | 冻结配对程序运行一次；24项原始计数交叉核对一致；已有工程检查与真实模型采集分开，不用模拟测试冒充模型结果 |
| 可查看、可复核并复用已有模型 | [使用入口](../README.md)、[独立复现说明](../docs/REPRODUCING.md)、[模型文件核验](final_model_file_verification.json) | 可见输出索引已补齐；9个登记模型文件哈希一致；导出使用本机相对链接，不复制4.28GB权重 |
| 最终项目置于新outputs/cww_final，保留旧输出 | 导出清单、实际文件哈希、导航链接、模型路径、无权重便携包 | 实际导出清单、文件哈希、导航链接、模型链接及CLI导入已核验；便携归档的独立核验记录保存在输出目录 |

## 核验范围

发布门槛要求正式台账闭合、双方全部288次结束、测试可见阶段全部审阅、配对分析绑定最终来源哈希及注册方法文件未变。模型与理论冻结文件已经独立核验；已对实际复制文件逐一核对清单与入口，CLI仅执行--help确认导入，没有重跑实验。便携包不包含模型权重或本机模型链接。

报告明确：这些已查看的构造案例属于探索性比较；固定Qwen实现不代表所有LLM，当前顾问不代表所有CWW；代理证据审阅不是人类理解或评分者一致性实验。模型保真、任务正确、人类理解不合成同一个准确率。旧审计和开发材料按原样保留以供追溯。
