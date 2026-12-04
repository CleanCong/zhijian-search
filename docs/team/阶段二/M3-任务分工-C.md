# M3 · 任务分工：C

> 冻结日期：2026-12-04　｜　依据 [`M3-总体设计与任务分工.md`](M3-总体设计与任务分工.md)
> 你的工作包：**M3-2 追问 API** + **M3-4 集成统筹**
> 并行：**M2 正式关闭的四项收尾**

---

## 一、你负责什么

| 工作包 | 交付 |
|---|---|
| M3-2 | 追问 API、唯一答案生成、grounding 判定、缓存、Trace |
| M3-4 | 前后端联调、回归测试、功能开关、集成统筹 |

**你是唯一答案生成与 grounding 判定负责人。**

```
A 只提供包内检索与证据组织
B 只展示
你不生成一套答案的同时让 A 也生成一套
```

---

## 二、追问固定流程

```
用户问题
  ↓
C：加载当前 KnowledgePackage
  ↓
A：检索相关 Claims / Evidence / Controversies
  ↓
C：判断证据是否充分
  ├── 有直接证据  → evidence
  ├── 有材料支持推断 → inference
  └── 没有充分依据 → unknown
  ↓
C：生成统一格式的答案
  ↓
B：展示答案、依据和来源类型
```

---

## 三、API 契约

**路径**：`POST /api/v1/packages/{package_id}/questions`
**请求**：`{ "question": "..." }`

**响应**：

```json
{
  "answer": "...",
  "grounding": "evidence",
  "evidence_ids": ["evidence_001"],
  "claim_ids": ["claim_001"],
  "request_id": "..."
}
```

**现有占位**：

```
backend/api/routes/knowledge.py     ask() 目前返回结构化占位
backend/api/schemas/generation.py   AskData.answer 是 dict，需定稿成强类型
docs/team/阶段二/接口契约清单.md   第 295 行 AskResponse（占位）
```

---

## 四、grounding 判定规则（你做校验，不让模型自己定）

```
evidence
  必须提供至少一个有效 evidence_id
  且这些 Evidence 确实支持答案

inference
  必须提供相关 claim_ids
  有相关 Evidence 时也应提供 evidence_ids
  必须明确标记为推断

unknown
  两个 ID 列表允许为空
  答案必须明确说明当前知识包没有足够依据
```

**两条硬约束**：

```
· 检索到了相关 Evidence ≠ 答案属于 evidence
  必须检查是否真正支持答案
· 不允许模型自行给出一个没有依据的分类
  C 侧做结构和依据校验后再返回
```

**命名注意**：用 `evidence`，不用 `cached_evidence`。
`cached` 会被误读成"缓存命中"，但这里表达的是"知识依据类型"。
缓存是你的技术实现，不该混进知识来源分类。

---

## 五、边界

```
· 只围绕当前 KnowledgePackage，不跨 Package
· 不触发全网检索
· 允许查看 Evidence 的原始来源 URL（证据溯源，不是重新检索）
· 关联问题点击后进入当前包内追问，不创建新任务
· 包内依据不足时返回 unknown，明确告知
```

---

## 六、Trace 与缓存

```
Trace 记录追问的：
  package_id / question / grounding / evidence_ids / claim_ids / 耗时
  —— 与 M2 逐帧音频 Trace 同样的排查价值

缓存：
  同一 package_id + 同一 question 可复用
  但缓存键不含 grounding 判定结果，判定每次都要做结构校验
```

---

## 七、集成职责

```
[ ] health.features.dialogue 从 false 变 true（仅 M3-4 完成时）
[ ] GenerationResult / KnowledgePackage 结构不变
[ ] 不破坏 M1/M2 已验收主流程
[ ] 现有回归测试全绿（仓库当前基线，不固定数量）
[ ] 前后端联调走通
```

---

## 八、并行：M2 正式关闭的四项收尾

**不阻塞 M3 启动。**

```
[ ] 密钥安全   确认旧 DASHSCOPE_API_KEY 已吊销、新 key 已配
               日志与 Trace 不泄露凭证
               —— 由项目负责人处理，你负责验证与记录

[ ] 文档同步   M2 进度总览里 B 的 1d/1e/1f 状态 ✅ 已完成（b6f6be8）

[ ] 完整演示   提问→检索→知识包→证据争议→图文讲解→音频播放
               结果填进 M2-ABC联合验收报告.md 第六节

[ ] 归档       联合报告已提交（b6f6be8），演示结果待填
```

**当前 M2 状态不能写成"全部评审通过、正式关闭"**：

```
A 有条件通过 · B 通过 · C 核心通过
技术评审基本完成，正式归档与交付收尾尚未完成
```

---

## 九、推进顺序

```
第一批  A 做知识包增强（你准备契约与占位改造）
第二批  A 给检索能力 → 你完成追问 API 和 grounding 校验 → 交 B 接 UI
第三批  B 做交互展示 → 你统筹集成与回归

全程并行：M2 的四项收尾
```

---

## 十、一句话

> 你这次最该守住的不是一个接口，是 `evidence / inference / unknown` 这条边界。
> 用户看到的是有来源的知识、明确标记的推断，还是诚实承认的未知——由你的判定决定。
> 这条边界应成为产品后续所有知识交互的统一原则。
