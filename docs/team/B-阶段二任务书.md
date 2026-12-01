# B · 阶段二任务书

> 生效 2026-12-01　｜　执行依据
> 上位文档：[`B-任务书.md`](./B-任务书.md)（总体职责边界，仍然有效）
> 历史记录：[`B-阶段一交付报告.md`](./B-阶段一交付报告.md)

**本阶段目标：不是交付更多页面，而是让用户输入一个问题后，系统真正跑完「知识构建 → 讲解生成 → 音频合成 → 继续探索」这条链路。**

---

## 零、先看这三条

1. **阶段一的代码继续用**，不重搭。本阶段是在现有 React + Vite + TS 上前进。
2. **F1–F5 是返工，不是新功能**。它们都是阶段一留下的语义失真问题，优先级高于 B6。
3. **B6 才是本阶段的核心**。UI 美化放最后，别再花时间调样式。

---

## 一、阶段一问题修复

### B-F1 · Claim 来源与证据关系的语义混淆（P1）

**现状**：`getClaimEvidence()` 把 `origin_evidence_ids`、`evidence_ids`、`claim_evidences` 三个来源合并处理，没有关系记录时默认补 `relation: 'supplements'`。

**为什么这是错的**：

```
origin_evidence_ids  这条 Claim 从哪几条材料抽出来的   → 来源记录
ClaimEvidence.relation  材料是否支持/反驳它            → 关系判断
```

抽出来的那几条里，可能有两条在反驳它。默认补成"补充证据"，等于凭空造出一个正面关系。

**要改成**：

| 情况 | 展示 |
|---|---|
| 有 ClaimEvidence 且 accepted | 真实 relation（支持/反驳/补充/仅提及） |
| 有 ClaimEvidence 但 pending | 「关系待判断」 |
| 只有 origin_evidence_ids，无关系记录 | 「抽取来源」 |
| **任何情况都不允许** | 默认补成 supports / supplements |

**验收**

- [ ] 只有 origin 的材料不显示为"补充证据"
- [ ] pending 显示"待判断"，不显示为已确认关系
- [ ] 同一 Evidence 不因多个字段重复展示
- [ ] 抽取来源数量不等于支持证据数量

**交付**：改后的逻辑 + 单元测试 + 五种状态的截图

---

### B-F2 · 低可信 Claim 被隐藏、争议只展示第一条（P1）

**现状**：

```tsx
data.claims.filter(c => c.display_confidence !== 'low')   // 直接过滤掉
data.controversies[0]                                      // 只看第一条
```

**问题**：低可信 Claim 消失、多条争议只显示一条、未被第一条争议引用的 Claim 找不到。

**要改成**：

1. 遍历全部 `controversies`
2. **不删 low**，折叠到「证据不足 / 尚待确认」区，可展开
3. 四种状态用不同文案：`disputed` / `partially_supported` / `insufficient` / `supported`
4. 争议必须保留各方观点及关联证据

**验收**

- [ ] 所有 Claim 都能在页面上找到
- [ ] 所有 Controversy 都被展示
- [ ] disputed 显示争议状态 + 对应证据
- [ ] partially_supported 不显示成确定结论
- [ ] 无争议、多条争议、缺可选字段时都不崩

**交付**：修复组件 + 多条争议的测试数据 + 单元测试 + 截图

---

### B-F3 · 前端类型与后端 Schema 不一致（P1）

**现状的字段偏差**：

| 字段 | 当前 | 应为 |
|---|---|---|
| `Evidence.url` | `string` | `string \| null` |
| `ClaimEvidence.relation` | 缺 `mentions` | 完整四值 |
| `ClaimEvidence.confidence` | `number` | `number \| null` |
| `EvidenceStatus` | `unsupported` | `insufficient` |

**规则**：

1. 以后端 Pydantic 为准，`npm run gen:types` 生成
2. nullable 字段如实声明，不要用 `!` 强行断言
3. UI 类型可以有自己的，但必须从后端类型派生，不能重写字段
4. **不许用 `as any` 绕过检查**——那等于把类型检查关掉

**一个坑**：`pending` 记录的 `relation` 是占位的 `mentions`、`confidence` 是 `null`。不能把它当成真实的"仅提及"关系。

**验收**

- [ ] 字段名与类型和后端一致
- [ ] 枚举值完整
- [ ] `gen:types` / `check:types` / `build` 三个命令都过
- [ ] 没有为通过编译而隐藏错误

---

### B-F4 · API Client 错误处理（P2，可并行）

要区分处理的七种情况：

```
HTTP 非 2xx · 后端 JSON 错误 · 非 JSON 响应
网络失败 · 超时 · 空响应 / data 为 null · request_id 追踪
```

**验收**

- [ ] 错误类型可区分
- [ ] 页面能展示人话错误（不是 `[object Object]`）
- [ ] 失败响应不被当成成功数据
- [ ] `request_id` 能在日志/提示里找到（方便贴给 C 查）
- [ ] 失败后可重试

---

### B-F5 · 播放器音频同步设计（P1，随 B8 完成）

**现状**：定时器推进全局时间轴。

**问题**：分段音频里，第 2 个 Scene 从全局 5000ms 开始，但它自己的音频文件从 0 秒开始。直接拿全局时间当 `currentTime`，会跳到文件末尾。

**改法**：

```ts
audio_current_time = (elapsed_ms - scene.start_ms) / 1000
```

最终以**真实音频播放进度**为同步基准。

必须处理：Scene 切换、播放暂停、拖动时间轴、音频加载中、播放结束、加载失败、各段时长不一致。

**验收**

- [ ] 音画同步
- [ ] 字幕跟当前音频时间一致
- [ ] 拖动后画面与音频同步跳转
- [ ] 暂停时两者同时停
- [ ] 切 Scene 不会跳到文件错误位置
- [ ] 无音频时能降级为纯字幕播放

---

## 二、核心业务任务

### B6 · Script Generator（P0）

```python
# backend/generation/script_generator.py
def generate_script(package: KnowledgePackage, depth: str) -> Script: ...
```

**这是本阶段最重要的一件事。** 它决定知识包能不能变成一个"讲得清楚且不失真"的讲解。

**十二条要求**，其中三条是红线：

| 红线 | 说明 |
|---|---|
| **不能把 disputed 改成 supported** | 包里说有争议，讲解里就必须说有争议 |
| **不能把 partially_supported 说成确定事实** | "有材料这么说" ≠ "事实如此" |
| **不能为了流畅删掉争议** | 顺滑的假答案比磕巴的真答案危害大 |

其余要求：

```
③ 内容围绕 package 的 Claim 和 Evidence，不自创
④ 每帧保留 claim_ids / evidence_ids
⑤ highlight_terms 必须来自 glossary
⑥ Visual 只能用六种：illustration|text|diagram|chart|formula|comparison
⑦ order 从 0 连续唯一
⑧ 时间轴整数毫秒
⑨ 通过 Script 模型校验
⑩ 失败返回明确错误，不产出结构不合法的 Script
⑪ 相同输入重复生成，Scene 数量和结构稳定（不要求文字逐字一致）
```

**必须测的八种输入**

```
1. 普通 supported Claim
2. partially_supported
3. disputed
4. insufficient
5. 多条争议同时存在
6. 缺 glossary 或 related_questions
7. 空包 / 不完整输入
8. 引用不存在的 claim / evidence
```

**交付**：`script_generator.py` + prompt + 单元测试 + 一份真实 package + 一份生成结果 JSON

---

### B7 · Depth Adapter（P0）

同一份知识包出三档：`beginner` / `advanced` / `professional`。

**核心约束**：三档共用一个 KnowledgePackage，**切换深度不重新检索、不重跑 Extractor 和 Matcher**。

**可以变**：术语密度、解释深度、类比、技术细节
**不能变**：证据状态、争议结论、来源引用

**验收**

- [ ] 三档 `package_id` 一致
- [ ] 不触发检索
- [ ] 三档差异明确（不是换个语气）
- [ ] 三档的 Claim / Evidence 引用都合法
- [ ] 争议在三档中都保留
- [ ] 一档失败不影响其他档
- [ ] 按 `package_id + depth` 缓存，命中不重生成

**交付**：`depth_adapter.py` + 三档 JSON + 差异对比 + 缓存与降级测试

---

### B8 · TTS Adapter + Audio Manager（P1）

```
backend/generation/
├── tts_adapter.py
└── audio_manager.py
```

**按 Scene 分段合成**，不要整段生成再猜时间点。

**主选阿里云百炼 CosyVoice v3-flash**（国际部署），Adapter 隔离服务商。

**要点**

1. 每帧写 `audio_url` 和 `audio_duration_ms`
2. 时长必须来自真实音频，不能估
3. 完成后 `recalc_timeline()`
4. **不改 Scene.order**
5. 单帧失败要有明确状态，**不许伪造音频**
6. 前端能访问到 URL

**音质验收**：1000 字中文稿，含数字、英文缩写、术语、长句、问句；试听 ≥2 种音色，看断句、停顿、专名读音、长句自然度。

**交付**：两个 py 文件 + 真实多段音频 + 元数据 + 音质记录 + 时间轴重算结果

---

### B9 · 追问与关联问题（P1）

**追问**：返回文字或结构化卡片，**不重新生成讲解、不触发 TTS**，尽量复用已有知识包。

**证据不足时要说不足**，不能把推测包装成事实。

**关联问题**：点击能发起新一轮探索。

**验收**

- [ ] 能提交追问并拿到文字答案
- [ ] 不触发 Script Generator / TTS
- [ ] 有 Evidence 时能引用来源
- [ ] 无证据时明确说明
- [ ] 关联问题能开始新任务

---

### B10 · 真实数据集成（P0，最终验收）

前端彻底从 Mock 切到真实 API。

**完整链路**

```
输入问题 → C 建任务/检索/知识构建 → A 出包 → B 生成脚本
→ B 三档适配 → B 合成音频 → C 返回 → React 展示
→ 追问 / 关联探索
```

**验收**

- [ ] 真实问题能建任务
- [ ] 状态正确更新
- [ ] 展示真实 package 和 script
- [ ] 三档可切且不重新检索
- [ ] 播放真实音频，音画字幕同步
- [ ] Claim 能查到 Evidence
- [ ] disputed / partially 正确展示
- [ ] 追问和关联问题可用
- [ ] **不依赖本地 Mock 也能跑完上述流程**

**交付**：集成代码 + 一次真实端到端运行记录 + package JSON + 三档 Script JSON + 一段真实音频 + 录屏 + 集成测试报告

---

## 三、开发顺序

| 阶段 | 任务 | 说明 |
|---|---|---|
| 1 | **F1 + F2 + F3** | 先修语义失真和类型，否则 B6 建立在错的展示逻辑上 |
| 2 | **B6** | 核心 |
| 3 | **B7** | 三档 |
| 4 | **B8** | 音频 |
| 5 | **F5** | 接真实音频，改同步 |
| 6 | **B9** | 追问 |
| 7 | **B10** | 全链路 |
| 并行 | F4 | 随时可做 |

**不要**先做 UI 美化。现在页面能看，缺的是内容生成。

---

## 四、协作边界

### 向 A 要

- 一份真实、完整、已 finalize 的 KnowledgePackage
- 覆盖四种 `evidence_status` 的测试数据
- 含多条争议、多条 Evidence 的复杂案例
- Schema 缺字段时**提出来**，不要自己改 `backend/models/`

### 向 C 要

- 可访问的真实 API
- OpenAPI 类型生成入口
- 任务状态与结果接口
- 音频存储与访问路径
- 前端生产部署配置

### 你必须遵守（七条）

1. 不改 A 的 Claim / Evidence 分析逻辑
2. 不改 C 的检索、数据库、任务管理
3. 不擅自改公共 Schema
4. **不在浏览器里生成 Script 或调 TTS**
5. 不改 Evidence 的证据状态
6. 不丢 Scene 的 claim / evidence 追溯
7. 前端只消费后端真实数据

---

## 五、最终交付清单

| 类别 | 内容 |
|---|---|
| 问题修复 | F1–F5 代码 + 测试 |
| 脚本生成 | `script_generator.py` + 测试 + 真实 Script JSON |
| 深度适配 | `depth_adapter.py` + 三档 JSON |
| 音频 | `tts_adapter.py` `audio_manager.py` + 真实音频 |
| 前端 | 修复后的页面 + 真实 API 接入 |
| 追问 | 追问 + 关联问题 |
| 测试 | 单元 + 集成 + 构建结果 |
| 演示 | 端到端录屏 |
| 文档 | 阶段二交付说明、已知问题、验收报告 |

### 通过条件（十条全满足）

```
1. 阶段一 P1 问题全部修复
2. Script Generator 能处理真实 KnowledgePackage
3. 三档复用同一 package
4. TTS 按 Scene 分段，按实测时长重算时间轴
5. 前端播放真实音频，三者同步
6. 争议、证据状态、来源关系没有语义失真
7. 追问与关联问题可用
8. 全流程真实 API，不依赖 Mock
9. 测试与构建全过
10. 有真实端到端记录和交付说明
```

---

## 六、和原任务书的关系

| 文档 | 定位 |
|---|---|
| `B-任务书.md` | 职责边界、完整工作范围。**仍然有效** |
| `B-阶段二任务书.md`（本文） | 当前工作与验收标准 |
| `B-阶段一交付报告.md` | 历史记录，不覆盖 |

**本阶段没有列出的职责不自动取消**——比如 Scene Generator、Audio Manager、播放器、来源展示，仍然在你的范围内，只是归入了上面这些任务。

两份文档冲突时，先找 A、C 确认，**不允许单方面改公共契约**。
