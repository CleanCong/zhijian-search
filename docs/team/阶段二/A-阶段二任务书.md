# A · 阶段二任务书

> 版本 v1.0　｜　所属阶段二　｜　负责人 A
> 上级文档：`阶段二总任务书.md`　｜　角色边界：`../总职责/A-总职责.md`

## 一、阶段目标

> **提高 Claim/Evidence 关系判断的可靠性，完善覆盖、共识与争议分析，向 B 提供完整、可验证、可追溯的 KnowledgePackage。**

A 不负责前端、API、数据库、讲解脚本生成。

---

## 二、任务分解

### A2-1 · 人工标注评估集（P0 / M1）

这是本阶段唯一能证明"判断质量"的东西。没有它，后面所有优化都是盲调。

**做法**

1. 建 30–50 组标注样本
2. 覆盖六类场景：事实问题 / 科学原理 / 多条件限定 / 正反观点 / 语义改写 / 部分相关
3. 标注 `supports` `refutes` `supplements` `mentions`，以及**不应建立关系的候选**
4. 标记 `independence_key`
5. 保存判断依据和原文引用
6. 制定标注规范，保证口径一致

**交付**：标注规则 + JSON 数据 + 评估脚本 + 第一轮报告

**验收**

- [ ] 样本结构统一
- [ ] 判断依据可追溯
- [ ] 能跑 Matcher 评估
- [ ] **明确说明样本规模的局限**，不能把 30 组的结果说成"充分证明"

> 特别提示：飞机案例里那条「批评伯努利解释被判 refutes」的反例要收进标注集。
> 同类材料一条判 refutes、一条判 supplements，说明模型对「批评解释」与「否定事实」区分不稳。

---

### A2-2 · Matcher 评估与优化（P0 / M1）

**评估维度**

```
候选召回率（真证据有没有被筛掉）
零词面重合候选的价值
长度加成造成的误召回
Top-N 候选质量
不同 content_type 的影响
evidence_quote 是否为原文引用
```

**现有基线**

| 项 | 值 |
|---|---|
| 词项覆盖权重 | 0.62 |
| content_type 权重 | 0.23 |
| 长度加成 | 0.15 |
| accepted | conf ≥ 0.80 |
| needs_review | 0.60–0.79 |
| 降级 mentions | conf < 0.60 |

**四条约束**

1. 不得为提高支持数而降低匹配标准
2. 不得把模型 confidence 当作事实概率
3. 不得声称规则召回已解决语义召回
4. 保留 36 对 / 3 批预算，调整须与 C 确认

**交付**：优化代码 + 回归测试 + 前后对比 + 错误案例分析 + 预算验证

---

### A2-3 · 证据独立性与冲突识别（P0 / M1，**必须在 M1 收口**）

> 为什么必须在 M1 完成：B 的 Script Generator 需要知道
> 「哪些能当确定内容讲、哪些有反方证据、哪些证据不足、哪些关系还是 pending、
> 哪些所谓多条证据其实同源」。
> **A2-3 不做完，B 就可能把有争议的观点生成成确定性讲解。**

**六条要求**

1. 检查 `independence_key` 的生成和使用
2. 避免转载、同源虚增支持数
3. 同一 key 同时 supports/refutes 时，**双方都不计入有效数**
4. `internal_conflicts + 1` 并写 warning
5. **pending 不参与支持数、反驳数、状态计算和冲突分析**
6. 区分"真实矛盾"与"表述差异"

**状态规则（不得改动）**

```
refute ≥ 1                → disputed
无反驳 且 support ≥ 2     → supported
无反驳 且 support == 1    → partially_supported
无反驳 且 support == 0    → insufficient
```

**交付**：检查与优化 + Conflict Detector 测试 + 重复来源测试 + 同源正反测试 + 多支持多反驳组合测试

---

### A-Q1 · 证据分析覆盖与候选分配（P0 / M1）⚠️ 新增

> 背景：C 已完成预算基础设施（commit `18774b7`，254 tests）。
> 现在基础配额能保证「每条 Claim 都有机会」，但**第二轮剩余预算该给谁**还没定，
> 而这正是 A 的业务职责。

#### A-Q1-a · Claim 数量控制与筛选

| 项 | 要求 |
|---|---|
| 上限 | M1 暂定 **12 条**参与深度分析 |
| 不能怎么做 | 简单按置信度或候选分数取 Top 12 |
| 应该怎么做 | 尽量保留不同主题、不同观点、有价值的非典型 Claim |
| 未入选的 | **必须记录**，说明未纳入本轮的原因，不得伪装成已完成分析 |
| 放在哪 | **证据分析调度入口**，不要直接让 Extractor 少提取 |

**为什么不放在 Extractor**：抽取阶段丢掉的 Claim 后面再也拿不回来。
放在调度入口，至少它还在包里，只是这轮不深度分析，可以下一轮补。

#### A-Q1-b · 第二轮候选优先级

第一轮先保障基础配额（每条 2 个），第二轮剩余预算按这个顺序分配：

```
① 补充尚未覆盖的证据方向（不是机械优先 refutes）
   如果某条 Claim 已有反驳证据，就不该继续找反驳
② 独立来源（不同 independence_key）
③ 低覆盖 Claim（当前关系较少的）
④ 最后才按候选分数
```

**要输出可追溯的分配结果**：每个进入第二轮的候选，
为什么拿到预算、其他候选为什么被延后。

#### 验收

- [ ] 12 条上限生效，未入选 Claim 有明确记录
- [ ] 第一轮基础配额不被高分 Claim 垄断
- [ ] 第二轮体现「反方 / 独立来源 / 低覆盖」优先级
- [ ] 分配原因可通过 Trace 或分析报告追溯
- [ ] pending 仍不进真实关系统计和状态判断

**C 负责**：预算执行、统计、Trace
**A 负责**：候选关系的业务判断与分配策略
**不要重复实现** C 已完成的基础预算设施。

---

### A2-4 · Coverage Checker（P1 / M1）

**要识别的六种情况**

```
问题是否被 Claims 覆盖
哪些关键命题缺证据
哪些只有单一证据
哪些缺反方证据
哪些缺限定条件
```

**输出五态**：充分覆盖 / 部分覆盖 / 存在争议 / 证据不足 / 未覆盖

**交付**：实现 + 测试 + Coverage JSON + 知识缺口报告

---

### A2-5 · Consensus Analyzer（P1 / M1）

**要求**

1. 识别多个独立 Evidence 共同支持的观点
2. 识别有证据支持的不同观点
3. 识别无法判断的内容
4. **区分观点分歧与事实冲突**
5. **不以简单多数投票决定共识**
6. 保留观点对应的 Claim 和 Evidence 引用

**输出结构**：`current_consensus` / `disagreements` / `unresolved_questions` / `limitations`

---

### A2-6 · Analogy（P1 / M2）

- 明确 `source_domain` 和 `target_domain`
- 提供 `mappings`
- **必须填写 `limitations`**（类比最容易误导人）
- 关联 `related_claim_ids`
- **不得把类比作为 Evidence**

---

### A2-7 · Glossary（P1 / M2）

- 提取关键术语，3–5 个
- 定义简明准确
- 关联相关 Claim
- **定义不得超出证据支持范围**

---

### A2-8 · Related Questions（P1 / M2）

- 从知识缺口生成
- 从争议生成深入问题
- 从核心 Claim 生成延伸
- **不重复原始问题**
- 关联 Claim 或争议
- **不得把问题伪装成已有结论**

---

### A2-9 · KnowledgePackage 完整性验收（P0 / M2）

**九项检查**

```
1. 整合前述模块
2. ClaimEvidence 引用完整性
3. pending 不进入关系统计
4. origin_evidence_ids 仅表示抽取来源
5. display_confidence 与状态一致
6. 争议 / 类比 / 术语 / 关联问题引用完整
7. Coverage 与 Consensus 不与实际证据关系矛盾
8. 通过 assert_ready()
9. 至少 5 个不同类型的真实问题验证
```

---

## 三、跨模块交接

### 向 B 交付

包样例 · Claim/Evidence 完整引用 · ClaimEvidence 关系 · 状态与 display_confidence · Controversy · Analogy · Glossary · Related Questions · Coverage 与 Consensus

**四条必须说明**：

1. `origin_evidence_ids` 不代表支持证据
2. `supplements` / `mentions` 不计支持数
3. `pending` 不能被当作已判断关系
4. 不得删除 disputed 或 insufficient Claim

### 与 C 协作

提供构建入口、明确所需服务接口、提供可持久化对象、Schema 变更走提案。**不实现 API / Repository / 数据库。**

---

## 四、节奏

| 里程碑 | 内容 |
|---|---|
| M0 | 提供包样例 + 构建入口 + 已知质量限制 |
| M1 | **A2-1 至 A2-5**，其中 **A2-3 必须完成并通过测试**；A2-4/A2-5 出基础版 |
| M2 | A2-6 至 A2-9 |
| M2 | A2-6 至 A2-9，提供完整包，质量集成测试 |
| M3 | 配合端到端，修跨模块发现的语义问题 |

---

## 五、验收标准

- [ ] 标注集可运行评估
- [ ] Matcher 有量化结果
- [ ] 独立性有测试保障
- [ ] **pending 不污染统计**
- [ ] 冲突识别符合状态规则
- [ ] Coverage 能识别缺口
- [ ] Consensus 能区分共识/分歧/未知
- [ ] Analogy 有 limitations
- [ ] Glossary 和关联问题引用完整
- [ ] 包通过 `assert_ready()`
- [ ] 原有回归全过
- [ ] ≥5 个真实问题验证

---

## 六、禁止事项

```
不得单方面修改 Schema v1.0
不得把 origin_evidence_ids 当支持证据
不得把重复转载当独立证据
不得把 pending 计入关系判断
不得为让结果好看而删除争议
不得编造 Evidence 填补缺口
不得负责 B 的 Script Generator 或 C 的 API/数据库
```
