# M3 · 任务分工：A

> 冻结日期：2026-12-04　｜　依据 [`M3-总体设计与任务分工.md`](M3-总体设计与任务分工.md)
> 你的工作包：**M3-1 知识包增强** + **M3-2 包内检索能力**

---

## 一、你负责什么

| 工作包 | 交付 |
|---|---|
| M3-1 | Glossary、Analogy、Related Questions 的生成与填充 |
| M3-2 | 包内 Claims / Evidence / Controversies 的检索与上下文组织能力 |

**你不负责**：最终答案生成、grounding 判定、任何 UI。
这两项分别归 C 和 B。避免三套追问逻辑并存。

---

## 二、M3-1：三个字段的生成

**实现位置**：

```python
backend/knowledge/knowledge_builder.py  第 267-269 行

当前：
    analogy=None,
    glossary=[],
    related_questions=[],
```

这三行就是 M3-1 的全部改动入口。**不需要改 Schema**。

### Glossary

```python
GlossaryItem(
    term=...,
    definition=...,
    related_claim_ids=[...],     # 必须溯源到包内 Claim
)
```

要求：

```
· 从当前包的 Claims 里识别关键术语
· 每个 term 的 definition 能回溯到 Claim 或 Evidence
· 不凭空生成术语解释
```

### Analogy

```python
Analogy(
    title=...,
    source_domain=...,           # 借用的领域
    target_domain=...,           # 要解释的对象
    explanation=...,
    mappings=[{"from":..., "to":...}],
    limitations=[...],           # 必须非空
    related_claim_ids=[...],
)
```

**`limitations` 是硬要求**——类比最容易误导人，必须说清在哪里不成立。
例如"手伸出车窗感受气流"可以类比升力，但代表不了机翼周围的三维流场。

### Related Questions

```python
RelatedQuestion(
    question_id=...,
    question=...,
    reason=...,
    source="llm" | "zhihu_discovery",   # 必须标
    url=...,                             # 有源时保留
)
```

要求：

```
· source 必须区分是模型想的还是知乎真有人问的
· 点击后默认进入当前包内追问，不自动创建新检索任务
```

---

## 三、M3-2：包内检索能力

给 C 一个能力接口，输入问题和 KnowledgePackage，输出相关的：

```
Claims        相关主张
Evidence      相关证据
Controversies 相关争议
```

**你只负责"找出并组织材料"，不负责生成答案文本、不负责判断 grounding。**

C 拿到你组织的材料后，由他做唯一的答案生成和 evidence / inference / unknown 判定。

**有一点和你的实现有关**：C 只从你的返回值里取 **ID**，
Claim / Evidence 对象一律从当前 Package 里重新取，不采信你返回的对象内容。

所以：

```
· ID 必须是当前 Package 里真实存在的（C 会过滤包外 ID）
· 不需要复制对象、不需要重算证据状态，返回引用即可
· 但不要为了"看起来更相关"改写 claim_text 或状态 —— 那些改了也不生效
```

反过来也说明：你返回的 `Controversies` 目前 C 不消费（判定只用到
Claims / Evidence / ClaimEvidence），可以正常返回，留给 M3-3 展示用。

---

## 四、Schema 冻结约束（不可破）

```
✓ schema_version 保持 "1.0"
✓ 只填三个已有字段，类型不变
✓ 老客户端读到空 list / None 仍然正常

✗ 不新增顶层字段
✗ 不改 Claim / Evidence / ClaimEvidence
✗ 不改 relation 枚举（不新增 unknown）
✗ 不改已有字段语义
✓ 保留 Analogy.limitations 必填要求
```

---

## 五、降级原则

```
生成失败时允许三个字段为空
但正常生成任务不应该无条件伪造数据
必须保证溯源有效 —— 有 related_claim_ids / evidence 来源
```

**不要把"正常应该有值"变成"无论如何都填值"。**

---

## 六、验收标准（你这部分）

```
[ ] 真实生成任务里三个字段非空
[ ] 每项都有 claim / evidence 溯源
[ ] Analogy.limitations 非空
[ ] RelatedQuestion.source 正确标注
[ ] 生成失败时能降级为空且不报错
[ ] 现有回归测试全绿（以仓库当前基线为准，不固定数量）
[ ] M2 主链路不受影响
```

---

## 七、推进顺序

```
第一批只有你：先完成 M3-1
三个字段在真实生成流程中填出来，交 C 验证

第二批你再交 M3-2 检索能力
C 拿到后做追问 API，然后交 B 接 UI
```

**你不需要等 M2 正式关闭**，M2 的密钥和演示由 C 并行收尾。

---

## 八、一句话

> 这次不是"加三个新功能"，是"把三个预留字段填上真实、可溯源的内容"。
> Schema 一个字不改，你的活集中在 `knowledge_builder.py` 那三行和检索能力上。
