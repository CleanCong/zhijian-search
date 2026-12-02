# A · M1 交付报告

> 状态：已交付核心基础版
> 基线：324 passed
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

## 二、标注集评估

标注集共 36 项，覆盖任务要求的六类场景：

- 事实问题：8
- 科学原理：7
- 多条件限定：4
- 正反观点：7
- 语义改写：4
- 部分相关及不应建立关系：6

每项均包含判断依据和原文片段，`traceable_ratio = 1.0`。

特别保留了飞机解释反例：批评伯努利解释方式可判 `supplements`，否定事实命题才判 `refutes`。

**局限**：36 组属于人工评估集，不足以证明生产召回率充分；不能把该结果外推为统计充分证明。

## 三、Matcher 优化与预算

保留现有工程基线：

- 词项覆盖权重：0.62
- content_type 权重：0.23
- 长度加成：0.15
- accepted：confidence >= 0.80
- needs_review：0.60–0.79
- 低置信降级：mentions / needs_review

M1 增加：

- 入选 Claim 上限为 12 条。
- Claim 选择按主题/类型轮流覆盖，不按候选分数直接取前 12。
- 第一轮给入选 Claim 基础配额。
- 第二轮优先独立来源、低覆盖 Claim，候选分数只作最后排序依据。
- 分配原因写入 `candidate_allocations`。
- 未入选 Claim 写入 `unselected_claim_ids`。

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

Coverage Checker 可识别：充分覆盖、部分覆盖、存在争议、证据不足、未覆盖，以及缺单一证据、反方证据和限定条件的 Claim。

Consensus Analyzer 保持：

- current_consensus 为 supported Claim ID
- disagreements 保留 controversy 与 evidence 引用
- unresolved 保留 claim_id 和未解文本
- limitations 明确说明限制，不做简单多数投票

## 六、验证

```text
324 passed
```

聚焦验证覆盖：

- A2-1 标注集可运行
- pending 不污染统计或状态
- 同源正反不计有效支持/反驳
- 多支持多反驳组合反证优先
- Coverage 五态基础逻辑
- Consensus 不以多数投票决定
