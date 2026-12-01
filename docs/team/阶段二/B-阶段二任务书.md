# B · 阶段二任务书

> 版本 v1.0　｜　所属阶段二　｜　负责人 B
> 上级文档：`阶段二总任务书.md`　｜　角色边界：`../总职责/B-总职责.md`

## 一、阶段目标

> **把 A 交付的 KnowledgePackage 转换成用户能理解和交互的科普内容。**

核心是 `KnowledgePackage → Script` 这条转换链，以及阶段一遗留的展示层语义问题。

B 不负责 Claim/Evidence 的事实判断，不负责检索、数据库和基础 API。

---

## 二、任务分解

### B2-1 · 修复来源语义混淆（P1 / M1）

**问题位置**：`frontend/src/components/knowledge/utils.ts` 的 `getClaimEvidence()`

**现状**：把 `origin_evidence_ids`、`evidence_ids`、`claim_evidences` 合并处理，无关系记录时默认 `relation: link?.relation ?? 'supplements'`。

**为什么错**

```
origin_evidence_ids    这条 Claim 从哪几条材料抽出来的  → 来源记录
ClaimEvidence.relation 材料是否支持/反驳它              → 关系判断
```

抽出来的那几条里，可能有两条在反驳它。默认补成"补充证据"，等于凭空造出正面关系。

**七条要求**

| # | 要求 |
|---|---|
| 1 | 只有 ClaimEvidence 记录才展示真实 relation |
| 2 | `origin_evidence_ids` 只显示为「抽取来源」 |
| 3 | 关系未判定时显示「关系尚未判定」 |
| 4 | pending 显示「待判断」 |
| 5 | **不默认使用 supplements** |
| 6 | 不把来源数量当支持证据数量 |
| 7 | 同一 Evidence 不重复展示 |

**交付**：改后代码 + 展示测试 + 六种场景（四个 relation + pending + origin）的截图或数据样例

---

### B2-2 · 修复 Claim 与争议展示遗漏（P1 / M1）

**现状两处问题**

```tsx
// KnowledgePanel.tsx:13 —— 主列表直接删掉低可信
const mainClaims = data.claims.filter(c => c.display_confidence !== 'low')

// ControversyPanel —— 只渲染第一条
data.controversies[0]
```

**注意：B 已经做对了一半** —— 争议卡片内的低可信是折叠（`「支撑较弱·已收起」`），不是删除。问题在主列表。

**最严重的 case**：一条 low 的 Claim 如果**没被任何争议引用**，两处都看不到——主列表被 filter，争议卡片里没被引用。用户完全不知道它存在。

**要求**

1. 全部 Claim 可查看
2. low 可折叠但不能丢失（含**孤儿低可信**）
3. 全部 controversies 展示
4. 正确区分 `supported` / `partially_supported` / `disputed` / `insufficient`
5. 保留对应证据和来源
6. **不得通过 UI 过滤改变知识结论**

**交付**：改后代码 + 多 Claim / 多争议 / 四状态测试 + 截图

---

### B2-3 · 统一前后端类型（P1 / M1）

**四处偏差**

| 字段 | 当前 | 应为 |
|---|---|---|
| `Evidence.url` | `string` | `string \| null` |
| `ClaimEvidence.relation` | 缺 `mentions` | 四值完整 |
| `ClaimEvidence.confidence` | `number` | `number \| null` |
| `EvidenceStatus` | `unsupported` | `insufficient` |

**要求**

1. 以 Pydantic 和公共 Schema 为准
2. 尽量用 `npm run gen:types` 生成（`api.ts` 已是生成物，不要手改）
3. UI 类型用派生或显式转换
4. **不用 `as any` 或无条件断言绕过**
5. **pending 的特殊语义**：relation 占位 `mentions`、confidence 为 `null`，不能误认为已完成判断

**验收**：`gen:types` / `check:types` / `build` 三个命令全过

---

### B2-4 · API Client 健壮性（P2 / **M2**）

**七种情况**

```
HTTP 非 2xx · 后端 JSON 错误 · 非 JSON 响应
网络失败 · 超时 · data 为 null · request_id 追踪
```

**验收**：错误可区分 / 用户能看懂 / 失败不被当成功 / request_id 可追踪 / 可重试

---

### B-Q1 · 分析完整性展示（P0 / M1）⚠️ 新增

> 背景：C 已暴露 per-claim 统计（`18774b7`），A 将补 Claim 数量控制。
> 你负责的是**展示诚实**——不能把「没查完」显示成「查了但不够」。

#### 要区分的六种情况

| 后端情况 | 前端文案 |
|---|---|
| 分析完成 + insufficient | 证据不足 |
| 分析完成 + supported | 有支持证据 |
| 分析完成 + disputed | 存在争议 |
| **分析未完成**（`per_claim_deferred > 0`） | 分析未完成 |
| **尚未分析**（在 `claims_without_analysis` 里） | 尚未分析 |
| 未纳入本轮（A 输出） | 未纳入本轮分析 |

#### 最典型的错误

```
错误：只分析了 2 条候选，剩余 6 条因预算跳过，却显示「部分支持」

正确：分析未完成
      已发现部分支持证据，但还有 6 条候选未完成分析，
      暂不能作为完整调查结论
```

#### 数据从哪来

```
GET /api/v1/generations/{task_id}/trace → data.budget.*
```

字段定义见 `接口契约清单.md` 第六之二节。

#### 五条不能做的事

```
不在前端根据 per_claim_deferred 自行重算 evidence_status
不把 pending 的 mentions 当真实关系
不新增 unknown 等 Schema 枚举（v1.0 冻结）
不把 display_confidence 当完整性
不隐藏未分析的 Claim
```

**分析完整性 ≠ 证据状态 ≠ 展示置信度。三个维度。**

#### 验收

- [ ] 所有 Claim 都能展示，不因 `display_confidence=low` 隐藏
- [ ] 「分析未完成 / 尚未分析 / 未纳入本轮」能区分
- [ ] 不完整分析不显示成「部分支持」结论
- [ ] 所有争议可查看，不只第一条
- [ ] pending 占位关系不当真实证据展示

---

### B2-5 · Script Generator（P0 / M1）

```
backend/generation/script_generator.py
def generate_script(package: KnowledgePackage, depth: str) -> Script
```

**本阶段最重要的一件事。**

**三条红线**

| 红线 | 说明 |
|---|---|
| **不把 disputed 改成 supported** | 包里有争议，讲解里就要有 |
| **不把 partially_supported 说成确定事实** | "有材料这么说" ≠ "事实如此" |
| **不为流畅删掉争议** | 顺滑的假答案比磕巴的真答案危害大 |

**其余七条**

```
③ 内容围绕 package 的 Claim/Evidence，不自创
④ 每帧保留 claim_ids / evidence_ids
⑤ highlight_terms 必须来自 glossary
⑥ Visual 只能六种：illustration|text|diagram|chart|formula|comparison
⑦ order 从 0 连续唯一
⑧ 时间字段整数毫秒
⑨ 通过 Script 模型校验 + assert_ready()
⑩ 失败明确报错，不产出结构不合法的 Script
```

**九种必测输入**

```
supported / partially_supported / disputed / insufficient
多个 controversies / 缺字段 / 空包 / 非法 Claim·Evidence 引用 / 非法 order
```

---

### B2-6 · Depth Adapter（P0 / M1）

三档：`beginner` / `advanced` / `professional`

**核心约束**：三档共用一个包，**不重复触发检索、Extractor、Matcher**。

| 可以变 | 不能变 |
|---|---|
| 解释复杂度 | Claim 状态 |
| 术语使用密度 | Evidence 关系 |
| 内容组织 | 争议结论 |

**其他要求**：`package_id + depth` 缓存；单档失败不影响其他档。

---

### B2-7 · Scene Generator（P1 / M2）

1. Script → 可播放 Scene
2. Scene 保留 `claim_ids` / `evidence_ids`
3. `order` 唯一且从 0 起
4. Visual 六种枚举
5. **不在前端重新推断 Claim/Evidence 关系**
6. 时间轴与逻辑顺序分开管理
7. 音频时长变化时允许后端重算时间轴

---

### B2-8 · TTS Adapter 与 Audio Manager（P1 / M2）

**按 Scene 分段合成**，不整段生成后猜时间点。

主选阿里云百炼 CosyVoice v3-flash，Adapter 隔离服务商。

**要点**

```
每帧写 audio_url 和 audio_duration_ms
时长来自真实音频
完成后 recalc_timeline()
不覆盖 Scene.order
支持无音频模式
支持失败重试和状态记录
```

**时间同步（重要）**

```ts
// 不能直接用全局时间做 audio.currentTime
const audioTime = (elapsed_ms - scene.start_ms) / 1000
```

最终以真实 audio 播放进度为同步基准。

**音质验收**：1000 字中文稿（数字/缩写/术语/长句/问句），试听 ≥2 种音色。

---

### B2-9 · 追问与关联问题（P1 / M2）

1. 返回文字或结构化卡片
2. **不重新生成视频**
3. **不重复调用 Script Generator 和 TTS**
4. 优先复用已有包和 Evidence
5. 证据不足时明确说明
6. 关联问题可发起新任务
7. 追问结果保留 Claim/Evidence 引用

---

## 三、与 A / C 的交接

### 从 A 获取

包 · Claims · Evidence · ClaimEvidence · Controversies · Analogy · Glossary · Related Questions · Coverage 与 Consensus

**必须保留原始语义，不得把来源改成支持关系。**

### 与 C 协作

要：Script Generator 的后端调用入口 / Script·Scene 存取接口 / 任务与错误状态 / TTS 调用与音频存储 / OpenAPI 类型生成。

**B 负责 generation 业务逻辑和前端，不负责 C 的基础 API、数据库、任务系统。**

---

## 四、节奏

| 里程碑 | 内容 |
|---|---|
| M1 | **B2-1 / B2-2 / B2-3 / B2-5 / B2-6**，完成展示修复和 Script/Depth |
| M2 | **B2-4 / B2-7 / B2-8 / B2-9**，完成 Client 健壮性、Scene/TTS、追问 |

**B2-4 推到 M2 的原因**：M1 已同时承担三个返工（B2-1/2/3）和两个核心新建（B2-5/6），
负载是三人中最重的。API Client 的健壮性可以等真实联调暴露问题后再补。

### M1 的两个交付节点

```
M1 前半段：Script Generator 最小可用版
           —— 能消费真实包、生成合法 Script，先跑通主流程

M1 后半段：补 disputed / insufficient / 多争议 / 非法引用等边界
           —— 并完成 Depth Adapter
```

**不要一次性追求完整功能而拖住整个 M1。**
| M3 | 真实 API 全链路，清除生产链路对 Mock 的依赖 |

---

## 五、验收标准

- [ ] 来源语义正确
- [ ] 所有 Claim 和争议可查看（含孤儿低可信）
- [ ] 前后端类型一致
- [ ] Script Generator 通过测试
- [ ] 三档 Depth Adapter 可用
- [ ] Scene 引用完整
- [ ] TTS 生成真实音频
- [ ] 音频与时间轴同步
- [ ] 追问不重复生成
- [ ] 真实 API 全链路可运行
- [ ] `check:types` 和 `build` 通过

---

## 六、禁止事项

```
不得修改 A 的 Claim/Evidence 判断
不得删除争议或低可信 Claim
不得将 origin_evidence_ids 当成 supports
不得把生成逻辑放在浏览器
不得让深度切换重新检索
不得在前端自行修改后端时间轴
不得在生产流程依赖 Mock
```
