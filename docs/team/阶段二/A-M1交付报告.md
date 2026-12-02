# A · M1 交付报告

> 状态：已交付核心基础版
> 验证：333 passed
> 报告日期：2026-12-02

## 一、交付清单

| 交付项 | 状态 | 位置 |
|---|---|---|
| 标注规则 | 已完成 | `docs/team/阶段二/A2-1标注规范.md` |
| 36组标注数据 | 已完成 | `data/m1_relation_annotations.json` |
| 标注评估入口 | 已完成 | `backend/evaluate_matcher.py` |
| 独立性与冲突计算 | 已完成 | `backend/models/claim.py`、`backend/evidence/evidence_matcher.py` |
| Coverage Checker | 已完成基础版 | `backend/knowledge/coverage_checker.py` |
| Consensus Analyzer | 已完成规则基础版 | `backend/knowledge/consensus_analyzer.py` |
| 四状态知识包样例 | 已完成 | `data/m1_knowledge_package_four_states.json` |

## 二、标注集评估（运行结果）

标注集共 36 项，覆盖以下场景：

- 事实问题：8
- 科学原理：7
- 多条件限定：4
- 正反观点：7
- 语义改写：4
- 部分相关：5
- 不应建立关系：1

每项均包含判断依据和原文片段，`traceable_ratio = 1.0`。新增 `python backend/evaluate_matcher.py --json`，依次运行 CandidateRetriever、
对召回的标注配对运行关系分类器，并输出候选召回指标、逐类 P/R/F1、混淆矩阵、
错误及 abstain 数。

本次实际运行：标注材料池中 36 对候选里，CandidateRetriever 召回 31 对，
5 对未召回；在 33 个应有关联的配对中召回 31 个，precision 1.0000、
recall 0.9394。该数值只说明当前小型、人工构造材料池上的候选表现。
关系分类器没有可用模型凭据，31 个召回配对的三个批次均失败，全部 abstain。
因此本次**没有有效的分类质量测量**；以全部 36 条计，accuracy / micro
precision / recall / F1 和 macro precision / recall / F1 均为 0.0000（不是模型
质量结论）。混淆矩阵中 31 项为 `abstain`、5 项为 `not_retrieved`，五个关系预测列均为 0。
错误数 36，批次错误数 3。
标注关系分布为 supports 13、refutes 14、supplements 4、mentions 2、
no_relation 3。

局限：数据文件只有 evidence_quote 而无完整 Evidence 正文；候选召回只在这组人工
标注材料池内衡量，不能代表真实检索全集召回率。分类指标覆盖真实关系分类器和
置信度阈值，但本次因无模型凭据无法测得分类质量。
`no_relation` 也不是分类器的输出标签，按错误保留而不映射为 `mentions`。36 组属于
人工评估集，不足以证明生产召回率充分；不能外推为统计充分证明。要得到有效分类
指标，需在安全配置模型凭据后重跑该命令。

## 三、Matcher 优化与预算

保留现有工程基线：

- 词项覆盖权重：0.62
- content_type 权重：0.23
- 长度加成：0.15
- accepted：confidence >= 0.80
- needs_review：0.60–0.79
- 低置信降级：mentions / needs_review

M1 增加：

- 每次分析最多选 12 条 Claim（不论候选对总数是否触及预算）。
- Claim 选择按主题/类型轮流覆盖，不按候选分数直接取前 12。
- 第一轮给入选 Claim 基础配额。
- 第二轮依次优先补充尚未覆盖的证据方向、独立来源、低覆盖 Claim，候选分数最后排序。
  方向由材料措辞做保守线索判断，不代表预判关系；报告明确记录“补充尚未覆盖的方向
  （候选材料待判，非预判关系）”。
- 所有选中及递延候选的分配原因写入 `candidate_allocations`；未入选 Claim 及理由
  写入 `not_selected_claim_ids` 与 `not_selected_reasons`。
- 每次分析硬上限 36 对、每批 12 对；调用者不能通过提高 `max_pairs` 绕过上限。

## 四、A2-3 独立性收口

已验证：

- pending 不参与 accepted/support/refute/status/conflict。
- `supplements` 与 `mentions` 不计支持数。
- 同一 `independence_key` 同时 supports/refutes 时，两边都不计独立来源。
- 同源冲突写入 `internal_conflicts` 和 warnings。
- `refute >= 1` → disputed。
- 无反驳且 independent support >=2 → supported。
- 无反驳且 support=1 → partially_supported。
- 无反驳且 support=0 → insufficient。

## 五、覆盖与共识基础版

Coverage Checker 可识别充分覆盖、部分覆盖、存在争议、证据不足、未覆盖和单来源
Claim。它不再仅因未观察到反证或限定条件就报告肯定性的“证据缺口”；这两类字段
保留在现有响应结构中，但在当前证据无法证明缺失时为空。

Consensus Analyzer 保持：

- current_consensus 为 supported Claim ID
- disagreements 保留 controversy 与 evidence 引用
- unresolved 保留 claim_id 和未解文本
- limitations 明确说明限制，不做简单多数投票

## 六、序列化与生成校验

`KnowledgePackage` 的私有 finalized 指纹在 JSON 反序列化后重新初始化，不新增
Schema v1.0 公开字段。`assert_ready()` 也会核对状态、独立支持数和反驳数与
ClaimEvidence 的一致性。回归测试执行 JSON 往返 → `assert_ready()` → Script Generator。

## 七、验证

```text
333 passed, 1 warning（FastAPI TestClient/httpx 依赖的 Starlette 弃用提示）。
```

聚焦验证覆盖：

- A2-1 36 行分类评估入口可运行并记录本次 3 个批次失败、36 条 abstain
- claim cap、方向优先级及 36 对调用硬上限
- JSON 往返后的 `assert_ready()` 与 Script Generator
- pending 不污染统计或状态
- 同源正反不计有效支持/反驳
- 同源正反进入 KnowledgePackage 后的 `internal_conflicts`、warning 与状态
- 多支持多反驳组合反证优先
- Coverage 不会将缺失反证/限定条件直接认定为证据缺口
- Consensus 不以多数投票决定
