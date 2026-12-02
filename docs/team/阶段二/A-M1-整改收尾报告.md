# A · M1 整改收尾报告

> 2026-12-02　｜　对应评审：M1-评审报告（六项阻塞）
> 结论：**两项修复完成，评估已完成（有凭据）**
> 但评估结果暴露出 supplements 类的严重缺陷，见第三节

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

## 三、A2-2 评估：已完成（有真实指标）

**之前 abstain 的原因找到了**：环境变量里没有 key，但 `backend/.env` 里有，
`llm_client` 会自动加载。之前的评估脚本没走到那一步。

**跑通后的结果**

```
样本 36 · 评分 31 · abstain 0

accuracy   0.6944
micro F1   0.7463
macro F1   0.5031
```

**分类型表现**

| 类别 | 精确率 | 召回率 | F1 | 样本数 |
|---|---|---|---|---|
| supports | 0.909 | 0.769 | **0.833** | 13 |
| refutes | 0.867 | 0.929 | **0.897** | 14 |
| **supplements** | **0.333** | **0.250** | **0.286** | 4 |
| mentions | 0.500 | 0.500 | 0.500 | 2 |
| no_relation | 0 | 0 | 0 | 3 |

**混淆矩阵**（行=人工标注，列=模型预测）

|  | supports | refutes | supplements | mentions | 未召回 |
|---|---|---|---|---|---|
| supports | **10** | 0 | 1 | 1 | 1 |
| refutes | 0 | **13** | 0 | 0 | 1 |
| supplements | 0 | **2** | **1** | 1 | 0 |
| mentions | 0 | 0 | 1 | **1** | 0 |
| no_relation | 0 | 0 | 0 | 0 | **3** |

### 三个必须正视的问题

#### ① supplements 被判成 refutes（4 条错 2 条，50%）

这正是之前凭观察记录的模式：

```
「课本上流传最广的解释是错的」        → refutes（错）
「确实利用压力差飞行，但等时到达错了」 → supplements（对）
```

前者批评的是**解释方式**，后者明确承认了**事实**，但模型都当成否定。

**50% 的误判率意味着「补充/部分支持」这类关系目前不可信。**

#### ② no_relation 3 条全部「未召回」

这其实**不一定是坏事**——3 条标注为「不应建立关系」的材料没进候选，
说明检索层把它们过滤掉了，结果是对的。

但评估口径把它算成错误（期望 `no_relation`，实际 `not_retrieved`）。

**建议**：评估脚本对 `no_relation` 单独处理，
「未召回」应记为正确排除，否则会低估检索层。

#### ③ supports 和 refutes 本身很准

```
refutes  13/14，只漏 1 条没召回
supports 10/13，错判的 2 条是判成了 supplements / mentions（方向没错，粒度错了）
```

**说明模型对「支持/反对」的方向判断是可靠的，问题出在「程度判断」。**

### 结论

```
可以说：  Matcher 能可靠区分「支持」和「反对」两个方向
不能说：  它分得清「完全支持 / 部分支持 / 仅提及」这三档
```

**A2-2 不能因为「有指标了」就标通过。**
supplements 的 F1 0.286 会直接影响：
- Claim 状态里的 `partially_supported` 是否可信
- 争议检测（supplements 被判 refutes 会制造假争议）

### 下一步（不阻塞联调）

| 动作 | 优先级 |
|---|---|
| 扩充 supplements 类样本（现在只有 4 条，指标不稳） | P0 |
| 看那 2 条误判的原文，确认是不是真分不清 | P0 |
| 评估脚本对 no_relation 的口径修正 | P1 |
| 调置信度阈值 | **暂时不动**，样本不足 |

---

## 四、M1 六项阻塞的当前状态

| # | 问题 | 状态 |
|---|---|---|
| B1 | 12 条上限没有无条件生效 | ✅ 已修（A 上一次提交） |
| B2 | 第二轮没有方向优先级 | ✅ 已修 + 本轮补了 reason 里的映射 |
| B2 | 分配原因不完整 | ✅ 已修 + 本轮分开两类语义 |
| B3 | Matcher 缺少与标注集的对比 | 🔶 **指标已出，但 supplements F1 仅 0.286** |
| B4 | 包序列化后 assert_ready 失败 | ✅ 已修（A 上一次提交） |
| B5 | B 的真实任务 Trace 失败用 demoBudget | 待 B |
| B6 | 未完成真实模式端到端联调 | 待 ABC |

**四项已闭环，一项（B3）有指标但有质量缺陷，两项在别人手里。**

B3 不再是「没数据」，而是「数据说明有问题」——这比 abstain 有价值得多。

---

## 五、下一步

评估已经能跑：

```bash
cd backend && python evaluate_matcher.py
```

**要做的三件事，按顺序**：

1. **把 supplements 样本从 4 条扩到 15 条以上**
   现在 4 条错 2 条，F1 0.286 —— 这个数字本身不稳，可能是样本太少

2. **看那 2 条被判 refutes 的原文**
   确认是「模型真的分不清」还是「标注口径有问题」

3. **评估脚本的 no_relation 口径**
   「未召回」对 no_relation 应该是正确结果，不该算错误

**不要做的**：调 0.80 / 0.60 阈值。36 组样本，调完不知道是真变好还是过拟合。

---

## 六、一句话

**代码层面 M1 的 A 部分已经收口**，剩下的是「拿真实数据证明它准不准」。

这个证明不能在没凭据的环境里完成，也不该用 abstain 冒充。
