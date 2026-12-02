# A · M1 整改收尾报告

> 2026-12-02　｜　对应评审：M1-评审报告（六项阻塞）
> 结论：**两项修复完成，一项评估未完成（缺凭据），M1 仍不能宣告通过**

---

## 一、本轮修的两个问题

### ① `not_selected_claim_ids` 混入了「没召回候选」的 Claim

**原代码**

```python
for claim in claims:
    if claim.claim_id not in deep_ids:
        if claim.claim_id in by_claim:
            reason = "Claim 选择上限为 12，按主题/类型轮转后未入选"
        else:
            reason = "没有召回候选材料，未进入关系分析"
        report.not_selected_claim_ids.append(claim.claim_id)   # ← 两种都加
```

**问题**：两种语义塞进一个字段。

| 情况 | 实际含义 | 应归入 |
|---|---|---|
| 有候选，但 12 条上限排除了 | 主动选择不分析 | `not_selected_claim_ids` |
| 压根没召回候选 | 根本没找到材料 | `claims_without_analysis` |

混在一起的后果：前端把「没搜到材料」显示成「未纳入本轮」，
**用户以为是系统主动选择不分析，实际是没搜到。**

**修后**

```python
if claim.claim_id in by_claim:
    report.not_selected_claim_ids.append(claim.claim_id)
    report.not_selected_reasons[claim.claim_id] = "Claim 选择上限为 12，..."
else:
    report.claims_without_analysis.append(claim.claim_id)
    report.not_selected_reasons[claim.claim_id] = "没有召回候选材料"
```

**顺带修了一个连带问题**：原来的统计段用 `if analyzed == 0` 判断，
会把「未入选」的 Claim 也算进 `claims_without_analysis`，同样违反语义。
现在加了 `and c.claim_id not in report.not_selected_claim_ids`。

### ② deferred 原因里的方向判断没做映射

**原代码**（同一文件第 408 行）

```python
hint = _direction_hint(evidence.content)          # counterevidence_wording
if hint != "unknown_wording" and hint not in selected_directions.get(cid, set()):
    #                                 ↑ selected_directions 存的是 supports/refutes
```

**两个枚举不同源**：

```
_direction_hint()        返回 counterevidence_wording / affirmative_wording / unknown_wording
selected_directions      存   supports / refutes
```

直接 `in` 判断**永远为 True**，导致即使某个方向已经分析过，
deferred 的原因仍然写「候选可补充尚未覆盖的方向」。

**修后**（与 allocation_key 里的写法对齐）

```python
target_direction = {
    "counterevidence_wording": "refutes",
    "affirmative_wording": "supports",
}.get(hint)
if target_direction and target_direction not in selected_directions.get(cid, set()):
    reason = "候选可补充尚未覆盖的方向，但预算已用尽"
```

**注意**：`allocation_key`（第 309 行）和 reason 生成（第 336 行）
本来就有映射，只有 408 行漏了。现在三处一致。

### ③ 顺手清掉一个重复字段

`to_dict()` 里 `not_selected_claim_ids` 和 `not_selected_reasons` 各出现两次。
Python dict 字面量后者覆盖前者，功能上无害，但读代码的人会以为有 bug。

---

## 二、验证

```
414 passed
```

新增三个测试：

| 测试 | 守什么 |
|---|---|
| `test_not_selected_only_counts_capped_claims` | 两类互斥，未入选必须带原因 |
| `test_not_selected_reasons_present` | 每个未入选 Claim 都要有原因文本 |
| `test_each_claim_in_exactly_one_bucket` | 每条 Claim 只落在「未入选 / 未分析 / 已分析」之一 |

**第三条是最强的约束**：它同时验证了互斥性和覆盖完整性。

---

## 三、A2-2 评估：未完成

**状态：31 对全部 abstain，没有有效测量。**

原因：分类器没有模型凭据，返回 `abstain`。

这意味着：

```
可以说的：  评估工具能跑通，能处理 31 对配对
不能说的：  Matcher 的准确率是多少、supports/refutes 混淆有多严重
```

**评审要求**：

> 在有凭据的环境下重跑，重点观察 supports/refutes、supplements 的混淆情况。
> 不要为了得到非零指标而调整置信度门槛。

这条我会照做——**但不在这个环境里**。当前环境的 `DEEPSEEK_API_KEY` 未配置
（也可能被每日重置清掉了），所以分类器只能返回 abstain。

**在没有真实指标之前，M1 的 A2-2 不能标通过。**

---

## 四、M1 六项阻塞的当前状态

| # | 问题 | 状态 |
|---|---|---|
| B1 | 12 条上限没有无条件生效 | ✅ 已修（A 上一次提交） |
| B2 | 第二轮没有方向优先级 | ✅ 已修 + 本轮补了 reason 里的映射 |
| B2 | 分配原因不完整 | ✅ 已修 + 本轮分开两类语义 |
| B3 | Matcher 缺少与标注集的对比 | ⚠️ **工具完成，指标缺失（abstain）** |
| B4 | 包序列化后 assert_ready 失败 | ✅ 已修（A 上一次提交） |
| B5 | B 的真实任务 Trace 失败用 demoBudget | 待 B |
| B6 | 未完成真实模式端到端联调 | 待 ABC |

**四项已完成，一项（B3）卡在凭据，两项在别人手里。**

---

## 五、下一步

**需要你（或环境）提供**：

```
DEEPSEEK_API_KEY    让分类器能真的判关系
```

配置后跑：

```bash
cd backend
python evaluate_matcher.py    # 应输出 P/R/F1 和混淆矩阵
```

**重点看什么**：

| 观察项 | 为什么 |
|---|---|
| refutes → supplements 的误判率 | 飞机案例里那条「批评解释被判反驳」就是这类 |
| supplements → refutes 的反向 | 两侧都要看，单向混淆说明模型有系统性偏向 |
| abstain 比例 | 如果还高，说明不是凭据问题而是提示词问题 |

**不要做的**：为了指标好看去调 0.80 / 0.60 阈值。36 组样本不够，
先看混在哪、为什么，再决定要不要动阈值。

---

## 六、一句话

**代码层面 M1 的 A 部分已经收口**，剩下的是「拿真实数据证明它准不准」。

这个证明不能在没凭据的环境里完成，也不该用 abstain 冒充。
