# A 集成验收报告

> 范围：Claim Extractor → Claim Merger → ClaimEvidence Matcher
> 版本：**v1.0**　｜　日期 2026-11-30
> Commit：`0729c63`　｜　测试：**189 passed**

这份文档是 A1/A2/Matcher 的**阶段性回归基线**，不是一次运行日志。
以后改这三个模块或预算策略，跑同一套案例对照，看有没有退化。

---

## 一、验收结论

| 检查项 | 结论 |
|---|---|
| Extract → Merge → Match 顺序 | ✅ 通过 |
| ClaimEvidence 引用完整性（无悬空 ID） | ✅ 通过 |
| `id_map` 多轮合并正确性 | ✅ 通过 |
| 状态计算与手工复算一致 | ✅ 通过 |
| 真实案例端到端 | ✅ 通过 |
| **预算约束执行** | ✅ 通过（4 次调用 ≤ 6 次上限） |
| **关系判断质量** | ⚠️ **通过但需观测**，有已知误判 |

**结论：通过。** 有一条不阻塞验收的风险项，见第四节。

---

## 二、预算约束

| 项 | 规则 |
|---|---|
| 知识构建阶段 LLM 调用上限 | **6 次** |
| Claim Extractor | 2 次（每批 ≤20 条，容量 40 条） |
| Relation Classifier | **3 次**（每批 12 对，最多 36 对） |
| 超出预算的候选 | 标记 `pending`，**不调用模型**，记原因与评分 |

### 实测

```
LLM 调用：Extract 1 次 + Matcher 3 次 = 4 次（上限 6）
候选关系对：72 → 分析 36，预算跳过 36
覆盖率：50.0%
```

### 关于 pending 的语义（重要）

`pending` 记录**保留在 ClaimEvidence 里**，但：

| 字段 | pending 记录的取值 |
|---|---|
| `relation` | `"mentions"` —— **占位值，不是判断结果** |
| `confidence` | `None` |
| `rationale` | "未分析：候选对数超出预算（评分 x.xx）" |
| `review_status` | `"pending"` |

**三条硬规则**，后续改动不得破坏：

1. `pending` **不参与** Claim 状态计算（`evaluate_claim_evidence` 只取 `accepted`）
2. `pending` **不计入** `relation_counts`（否则会显示"58 条仅提及"而实际只判了 6 条）
3. `pending` 的 `relation` 字段不可被解读为 mentions

> 这一条是写报告时才发现的问题：第一版统计把 36 条 pending 占位的 mentions
> 算进了关系分布，导致"mentions 34"这个数字完全是假的。已修。

### 两层守护（缺一层就能绕过）

只修报表不够。如果某处把 pending 的 relation 改成 `supports`，
统计等式仍然成立，语义却已经错了。

**报表层**（`test_relation_distribution_equation`）

```python
sum(rep.relation_counts.values()) == rep.candidate_pairs_analyzed
rep.analyzed + rep.deferred == rep.total
```

**数据层**（`test_pending_record_invariants`）

```python
for r in pending:
    assert r.relation == "mentions"     # 占位值
    assert r.confidence is None         # 没有置信度
    assert r.rationale                  # 写明未分析原因

for r in counted:                       # 非 pending
    assert r.confidence is not None
```

### 已知技术债：relation 承担了两种语义

`pending` 用 `relation="mentions"` 作占位，等于让一个字段同时表示
「模型判断为仅提及」和「还没判断」。

**长期应改为**：`relation` 可空（`Relation | None`），或新增 `"unknown"` 枚举值，
把「未判断」与「已判定」在数据结构上分开。

**为什么现在不改**：

- 契约已冻结（`v1.0-schema`），改枚举值要同步前端 TS 类型
- 当前已有两层守护，误用会立刻被测试拦住
- A 线正在冻结，不在这个节点动契约

记在这里，等 B 线完成后统一处理。届时本节的断言要同步更新。

---

## 三、数据与状态验收

### 3.1 数量

| 环节 | 数量 |
|---|---|
| 原始 Evidence | 16 |
| Extract 输出 Claim | 9（1 次调用，无效 0） |
| Merge 前后 | 9 → 9（0 组合并） |
| 候选关系对 | 72 |
| 实际分析 | 36 |
| ClaimEvidence 总数 | 72（其中 pending 36） |

### 3.2 关系分布（只统计真实判断）

```
supports     22
supplements   5
mentions      8
refutes       1
────────────────
合计         36   ← 与"实际分析对数"一致，可作为校验点
```

**校验规则**：`relation_counts` 的合计必须等于 `candidate_pairs_analyzed`。不等说明统计被污染了。

### 3.3 证据状态

```
supported     5
partially     3
disputed      1
insufficient  0
```

内部冲突来源：0 个。悬空 Claim ID：**0 个**。

### 3.4 状态计算规则（供复算）

```
存在 ≥1 个独立反驳     → disputed
独立支持 ≥2 且无反驳   → supported
独立支持 =1 且无反驳   → partially_supported
无有效支持             → insufficient

display_confidence：disputed/insufficient → low
                    partially → medium
                    supported → 按 model_confidence
```

只统计 `review_status == "accepted"` 的关系；
同一 `independence_key` 只算一次；知乎直答不计入独立来源。

---

## 四、已知问题（不阻塞验收，但要跟踪）

### 4.1 「批评解释方式」被误判为「否定事实命题」

**这是本次验收发现的最值得跟踪的问题。**

争议案例的原始材料包含两条意思接近的表述，模型给出了不同判断：

| 材料原文 | 模型判断 | confidence |
|---|---|---|
| 「课本上、科普视频里流传最广的那个解释……是错的。而且不是细节上的小错，是从根子上」 | **refutes** | 0.85 |
| 「飞机确实利用压力差飞行，伯努利方程也确实适用，但"等时到达"是人为添加的错误前提」 | **supplements** | 0.80 |

第二条明确写了"飞机确实利用压力差飞行"——**它不否定压力差，只否定"等时到达"这个前提**。判 `supplements` 是对的。

第一条同样是批评解释方式，却被判成了 `refutes`，导致这条 Claim 变成 `disputed`。

**当前处理：保留 disputed，不做人工修正。** 为了结果好看去改判断，会让这个反例失去价值。

**后续任务**：
- 在标注集里专门放 10–15 组「批评 A 说法 / 否定 A 本身」的对照样本
- 在 `relation_classifier` 的 prompt 里增加这条区分
- 改完后重跑本报告，看 disputed 是否减少（但**不能以"减少到 0"为目标**——真实的争议应该保留）

### 4.2 候选覆盖率只有 50%

72 对候选只分析 36 对。这不是实现失败，是预算策略的明确取舍。

**风险**：被跳过的 36 对是否集中在某些 Claim 上？

如果排序策略总是把某条 Claim 的候选排到后面，那条 Claim 可能长期缺少关键反证，却表现为"证据不足"而不是"没分析"。

**后续观测**：按 Claim 统计 `deferred / total` 的比例，看有没有某条 Claim 的候选被系统性跳过。

### 4.3 Claim 数量在 8–11 之间波动

`temperature=0` 能让数量收敛（同一输入 5 次都是 9 条），但**逐字确定性未保证**——
5 次运行的措辞各不相同，差异在「机翼上下表面」vs「机翼上下」这类同义改写。

**影响**：
- 演示一致性靠**缓存**保证，不靠模型确定性
- 回归时不要断言 `claim_text` 逐字相等

---

## 五、回归测试入口

### 5.1 运行命令

```bash
cd backend
python -m pytest tests/ -q                    # 全量，应 189 passed
python -m pytest tests/test_integration.py -q # 只跑集成，10 个
python -m pytest tests/test_claim_extractor.py -q  # 抽取与合并，41 个
```

### 5.2 硬断言 vs 观测值

改完代码后，**硬断言必须全过**，观测值允许波动但要记录变化。

**硬断言**（`tests/test_integration.py`，10 个）

| 测试 | 守护什么 |
|---|---|
| `test_pipeline_runs` | 三段链路能串起来 |
| `test_all_claim_evidence_ids_exist` | **ClaimEvidence.claim_id 必须在最终 Claim 列表里** |
| `test_all_evidence_ids_exist` | ClaimEvidence.evidence_id 必须存在 |
| `test_id_map_multi_round` | a,b,c,d 四个同义 → 全映射到 a；无自映射、无循环、不指向不存在的 ID |
| `test_merged_claim_ids_unique` | 合并后 ID 唯一 |
| `test_id_map_empty_when_no_duplicate` | 无重复时 id_map 为空 |
| `test_status_matches_relations` | 状态与手工复算一致 |
| `test_refute_creates_disputed` | 有反驳即 disputed，display=low |
| `test_no_relations_means_insufficient` | 全 mentions → insufficient |
| `test_merge_before_match_keeps_references` | 先合并后匹配不断链 |

**观测值**（每次跑记录下来，对比变化）

```
Claim 数量            9    （范围 8–11）
候选关系对            72
分析 / 跳过           36 / 36
关系分布合计          36   ← 必须等于"实际分析对数"
状态分布              5 / 3 / 1 / 0
悬空 ID               0    ← 必须恒为 0
LLM 调用次数          4    ← 必须 ≤6
```

### 5.3 这个案例的输入

```
data/raw/day1/evidence_from_search.json     16 条真实 Evidence
问题：为什么飞机那么重，却能飞起来？
```

换其他回归案例（扫地机器人、向量数据库）时，硬断言同样适用，观测值不同。

---

## 六、变更记录

| 日期 | 版本 | 变更 |
|---|---|---|
| 2026-11-30 | v1.0 | 首次验收；修复 pending 污染关系统计；记录关系判断误判风险 |
| 2026-11-30 | v1.1 | 补两层守护（报表等式 + 数据层不变量）；记录 relation 语义重载的技术债 |
