# 公共数据契约与协作规范

> 版本 **1.0**　｜　生效 2026-11-29
> 维护人：C　｜　**改字段必须三人确认，不允许单方面变更**
> 这份文档是 A / B / C 之间唯一的交接依据。任何人不得在自己目录里另定义一套相似模型。

---

## 0. 为什么需要这份文档

三个人并行开发，最容易出问题的地方不是业务逻辑，而是**各自按自己的理解定义了同一个对象**。

单独测试都通过，拼起来才发现：

- A 的 `evidence_ids` 是列表，B 期望的是对象数组
- B 的 `start_ms` 用秒，前端按毫秒算，字幕全程错位
- C 的 API 返回 `{code, msg, data}`，前端按 `{success, error}` 写

所以先把契约钉死，再并行。

---

## 1. 六条已锁定的规则

| # | 规则 | 为什么 |
|---|---|---|
| 1 | **Claim 状态由代码算，不由模型给** | 模型说 `supported` 不算数。`evidence_status` 只能由 `finalize()` 根据 ClaimEvidence 计算 |
| 2 | **Evidence 与 ClaimEvidence 分开存** | 一条材料可以支持 A 观点、同时反驳 B 观点。关系不能写在 Evidence 上 |
| 3 | **KnowledgePackage 必须自包含** | B 拿到它就够了，不许再去查 A 的内部对象或数据库 |
| 4 | **争议是独立对象，不等于 Claim 的 disputed 状态** | 一个争议主题可能涉及多条 Claim，需要独立表达"双方在争什么" |
| 5 | **时间轴统一用整数毫秒** | `start_ms` / `end_ms` / `audio_duration_ms` 全部 ms，不许秒和毫秒混用 |
| 6 | **公共字段只增不改，改动必须升级版本号** | 改字段名等于全链路返工 |

---

## 2. 数据契约

> **目录**：公共模型放在 `backend/models/`（原计划叫 `schemas/`，沿用现有目录，避免大规模改 import）。
> 状态标记：✅ 已实现且有测试　⬜ 契约要求但尚未实现

### 2.1 Evidence（证据来源）✅

```python
class Evidence:
    evidence_id: str              # ev_zh_0001 / ev_gl_0001
    source_type: str              # zhihu | web | paper | official | zhihu_direct_answer
    source_name: str              # 知乎 / 具体域名
    retrieval_channel: str        # 首个渠道
    retrieval_channels: list[str] # 全部渠道（同一来源可能被多个接口命中）
    title: str
    url: str | None               # 原始链接
    normalized_url: str | None    # 归一化链接，排查误合并用
    author: str | None
    published_at: str | None
    content: str
    content_type: str             # answer_excerpt | web_snippet | search_snippet | summary | direct_answer
    source_question_id: str | None
    independence_key: str         # 独立来源身份，判重唯一依据
    raw_metadata: dict | None     # AuthorityLevel / RankingScore 等
    credibility: str | None       # high | medium | low（暂时只用于排序）
```

**锁定规则**

| 字段 | 规则 |
|---|---|
| `source_type` | 内容实际来自哪里，**不是通过什么接口找到的** |
| `retrieval_channels` | 通过哪些接口发现。合并时取并集，不能只留一个 |
| `content_type` | **必须区分**。74 字的 `search_snippet` 不能当千字 `answer_excerpt` 用 |
| `independence_key` | 判独立来源的唯一依据。同一 URL 不同内容也必须同键 |
| `raw_metadata` | 原始字段留档，丢了就没法复查 |

### 2.2 Claim（原子观点）✅ 部分待补

```python
class Claim:
    claim_id: str                 # cl_0001
    claim_text: str               # 单条断言，不超过 120 字
    claim_type: str               # fact | mechanism | experience | opinion | recommendation

    topic: str | None             # ✅ 主题（用于聚类与争议分组）
    scope: str | None             # ✅ 适用范围（"2000 元档"）
    qualifiers: list[str]         # ✅ 限定条件（"南方潮湿地区"）

    origin_evidence_ids: list[str]  # ✅ 抽取自哪几条材料（**不等于支持关系**）

    model_confidence: float | None  # 模型自评，0-1
    evidence_status: str            # 代码计算：insufficient | partially_supported | supported | disputed
    display_confidence: str         # ✅ 真实字段（非 property），代码计算，可序列化
    independent_source_count: int   # 独立支持来源数
    refuting_source_count: int      # 独立反驳来源数
```

**锁定规则**

- `model_confidence` **不决定** `evidence_status`
- `evidence_status` 只能由 `finalize()` 算
- `display_confidence` 由代码算，规则如下（2026-11-29 拍板）：

  | evidence_status | display_confidence |
  |---|---|
  | `disputed` | **low** |
  | `insufficient` | **low** |
  | `partially_supported` | medium（上限） |
  | `supported` | 按 `model_confidence` 取 |

  `finalize()` 写入，`assert_ready()` 校验一致性——手工篡改会被拦住。
  **这是展示标签，不是经统计校准的事实概率。**
- **必须保留限定条件**。`"2000 元档差距不大"` 和 `"差距不大"` 是两个命题
- **不同限定或相互冲突的命题，不允许为了界面好看而合并**

### 2.3 ClaimEvidence（关系）✅

```python
class ClaimEvidence:
    claim_id: str
    evidence_id: str
    relation: str          # supports | refutes | supplements | mentions
    confidence: float|None # 关系判断置信度（不是事实可信度）
    rationale: str|None
    evidence_quote: str|None  # 原文依据片段
    review_status: str        # accepted | needs_review | rejected | pending
```

**状态计算规则（已实现）**

```
存在 ≥1 个独立反驳     → disputed
独立支持 ≥2 且无反驳   → supported
独立支持 =1 且无反驳   → partially_supported
无有效支持             → insufficient
```

**五条硬约束**

| 约束 | 说明 |
|---|---|
| 只有 `accepted` 参与状态计算 | `needs_review` / `pending` / `rejected` 一律不计入 |
| `supplements` / `mentions` 不计入支持数 | 背景和提及不等于证明 |
| 同一 `independence_key` 只算一次 | 同源多条不能虚增独立来源数 |
| 同源内部"既支持又反驳"要记 warning | 不能让它们互相抵消后当成正常证据 |
| `evidence_quote` 必须能在原文中验证 | 指不出依据的判断，多半是模型误读 |

### ⚠️ pending 的占位语义（三方必须一致）

**当前实现是技术债**：`pending` 记录的 `relation` 用 `"mentions"` 占位。

```python
ClaimEvidence(relation="mentions", confidence=None, review_status="pending")
```

所以 `relation == "mentions"` 有两种可能：

| 条件 | 含义 |
|---|---|
| `review_status == "accepted"` | 真实判断：仅提及 |
| `review_status == "pending"` | 占位：还没判断 |

**三条硬规则**

1. 判断是否真实 mentions，必须看 `review_status`，不能只看 `relation`
2. `pending` 不进支持数、反驳数、Claim 状态、冲突分析
3. `pending` 不进关系分布统计（`relation_counts`）

**校验等式**（可自查）

```
sum(relation_counts) == candidate_pairs_analyzed
analyzed + deferred == total
```

长期应把 `relation` 改为可空或新增 `"unknown"`。当前契约冻结，不改。

### 2.4 KnowledgePackage（A 交付给 B 的对象）✅ 部分待补

```python
class KnowledgePackage:
    schema_version: str            # ✅ "1.0"
    package_id: str                # kp_0001
    query: str
    generated_at: str              # ⬜ ISO 8601 带时区（待 A 实现）

    evidences: list[Evidence]
    claims: list[Claim]
    claim_evidences: list[ClaimEvidence]

    controversies: list[Controversy]     # ✅ 结构化
    consensus: list[str]                 # 存 claim_id，不是文本
    unresolved_questions: list[str]

    analogy: Analogy | None        # ✅ 结构化
    glossary: list[GlossaryItem]
    related_questions: list[RelatedQuestion]

    trace_summary: dict            # ⬜ 阶段耗时与统计（待 C 实现）
    warnings: list[str]            # 悬空引用等异常
```

```python
class Controversy:                 # ✅ 已实现
    controversy_id: str            # ct_0001
    title: str
    description: str
    claim_ids: list[str]
    evidence_ids: list[str]
    viewpoints: list[Viewpoint]

class Viewpoint:
    position: str
    claim_ids: list[str]
    evidence_ids: list[str]
```

**设计原则（重要）**

- `consensus` **不是「系统最终答案」**，它只是"材料中目前相对一致的观点"
- `unresolved_questions` 明确列出还不能解决的问题
- **不为了一句话的漂亮，把有争议的内容压成共识**

### 2.5 Script / Scene（B 交付给前端的对象）✅ 部分待补

```python
class Script:
    schema_version: str      # ✅ "1.0"
    script_id: str           # sc_0001
    package_id: str          # 必须能对上某个 KnowledgePackage
    depth: str               # beginner | advanced | professional
    title: str
    total_duration_ms: int   # 整数毫秒
    scenes: list[Scene]

class Scene:
    scene_id: str            # scene_001
    order: int               # ✅ 从 0 开始、同 Script 内唯一
    start_ms: int
    end_ms: int
    narration: str
    subtitle: str
    visual: Visual
    audio_url: str | None
    audio_duration_ms: int | None
    claim_ids: list[str]     # 必须能在 Package 找到
    evidence_ids: list[str]
    highlight_terms: list[str]  # 必须来自 glossary

class Visual:
    type: str                # illustration|text|diagram|chart|formula|comparison
    description: str
    asset_url: str | None
    data: dict | None        # ✅ chart 的数值、formula 的表达式
```

**锁定规则**

- `end_ms > start_ms`，单位为毫秒
- `claim_ids` / `evidence_ids` 必须能在对应 Package 中查到，否则前端点来源会空
- `highlight_terms` 必须来自 glossary，否则高亮后点不出解释
- `audio_url` 可以为空——TTS 未完成时播放器仍要能显示字幕和画面
- TTS 完成后由后端 `recalc_timeline()` 重算时间轴，**该函数必须幂等**（连续调用结果不变）

---

## 3. 交接关系

```
A：知识处理
  Evidence → Claim → ClaimEvidence → KnowledgePackage
                                        │
                                        ▼  完整 JSON
B：内容生成
  KnowledgePackage → Script → Scene → TTS
                            │
                            ▼  Script JSON + 音频
前端播放器
  时间轴 / 旁白 / 字幕 / 视觉 / 来源 / 术语

C：系统底座
  统一调用 A、B，负责 API、存储、任务、缓存、Trace
```

**跨模块只认三个入口**，内部辅助函数随便写，但不许别人直接调：

```python
# A 提供
build_knowledge_package(evidences: list[Evidence], query: str) -> KnowledgePackage

# B 提供
generate_script(package: KnowledgePackage, depth: str) -> Script

# C 提供
run_generation(query: str, depth: str) -> GenerationResult
```

三条要求：参数类型明确、返回类型明确、异常类型明确。**不返回随意拼装的 dict，不访问别人的数据库表。**

---

### 3.1 前后端类型同步：从 OpenAPI 生成，不手工维护

```
后端 Pydantic 模型（唯一真相源）
    ↓ FastAPI 自动产出 /openapi.json
    ↓ npx openapi-typescript
前端 src/types/api.ts（生成物，禁止手工编辑）
```

**为什么必须自动生成**：手工维护一套 TS interface 等于第二个真相源。
后端改了字段，前端编译能过、运行时才炸——这正好违背本规范第 2 条铁律。

`frontend/package.json` 里固定两条命令：

```json
{
  "scripts": {
    "gen:types": "openapi-typescript http://127.0.0.1:8000/openapi.json -o src/types/api.ts",
    "check:types": "tsc --noEmit"
  }
}
```

**规则**

| 规则 | 说明 |
|---|---|
| `src/types/api.ts` 是生成物 | 禁止手工改、禁止提交时手写的内容 |
| 业务便利类型单独放 | 例如 `SceneWithAudio`，但必须 `extends` 生成类型，不能重写字段 |
| 后端改字段后 | 重跑 `npm run gen:types`，前端编译报错即视为契约变更被发现 |
| PR 检查 | 改过 `backend/models/` 的 PR，必须附上重新生成的 `api.ts` |

### 3.2 开发与生产的路径约定

**开发时**（Vite 5173 + 后端 8000）：

```ts
// vite.config.ts
server: {
  proxy: { '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true } }
}
```

**生产时**（同一端口，沿用现有 `/app` 模式）：

```python
# backend/main.py
app.mount("/app", StaticFiles(directory="frontend/dist", html=True), name="web")
```

| 决定 | 说明 |
|---|---|
| 打包产物由 FastAPI 挂载 | 一个端口搞定，不需要额外 nginx，也不会有跨域问题 |
| **MVP 不使用 react-router** | 只有 Home / Result 两个页面，用状态切换即可。上了路由就要处理 SPA fallback，多一处出错点 |
| `dist/` 不进 Git | 由 CI 或部署脚本构建 |

> 这条必须先定，否则 B 按"前端独立部署"写、C 按"挂载"配，最后对不上。

## 3.3 责任边界

**C 管 Schema，不代表 C 有权单方面改变业务语义。**
A、B 对字段含义有异议时，必须三人共同确认。

| 公共对象 | Schema 维护 | 数据生产 | 消费方 |
|---|---|---|---|
| Evidence | C | C / Normalizer | A、B |
| Claim | C | **A** | B |
| ClaimEvidence | C | **A** | B |
| KnowledgePackage | C | **A** | B |
| Controversy | C | **A** | B |
| Analogy | C | **A** | B |
| Script / Scene | C | **B** | 前端 |
| API Response | C | **C** | 前端 |

---

## 4. ID 与格式规范

| 对象 | 前缀 | 示例 |
|---|---|---|
| Generation Task | `task_` | `task_7f3a2c` |
| Knowledge Package | `kp_` | `kp_0001` |
| Evidence（知乎） | `ev_zh_` | `ev_zh_0001` |
| Evidence（全网） | `ev_gl_` | `ev_gl_0001` |
| Claim | `cl_` | `cl_0001` |
| Controversy | `ct_` | `ct_0001` |
| Script | `sc_` | `sc_0001` |
| Scene | `scene_` | `scene_001` |

**禁止**：用列表下标代替 ID；把 Evidence 对象塞进 Claim；在 Script 里重复保存整条正文；前端自行拼 ID。

**格式**

- JSON 字段一律 `snake_case`
- 时间戳 ISO 8601 带时区（`2026-11-29T14:00:00+08:00`）
- 时间轴一律整数毫秒
- 空值用 `null`，不要混用 `""` / `"None"`
- 列表无数据返回 `[]`，不返回 `null`

---

## 5. Git 规则

```
main
 ├── feature/claim-extractor      （A）
 ├── feature/knowledge-builder    （A）
 ├── feature/script-generator     （B）
 ├── feature/frontend-player      （B）
 ├── feature/backend-api          （C）
 └── feature/storage-integration  （C）
```

| 规则 | 说明 |
|---|---|
| 不直接推 main | 一人一任务一分支 |
| 合并前跑本模块测试 | `python -m pytest backend/tests -q` 必须全绿 |
| 改公共契约要先说 | 涉及 `backend/models/` 的改动，三人确认后再动 |
| 契约不兼容时先修契约 | **不允许在调用方堆临时转换代码掩盖问题** |

---

## 6. 四层验收

| 层 | 内容 | 谁负责 |
|---|---|---|
| 1. 契约测试 | 所有公共对象能 Pydantic 校验、序列化后能还原、跨模块 ID 可解析 | C |
| 2. 单元测试 | 自己模块的正常/空/异常/边界输入 | 各人 |
| 3. 集成测试 | 真实 Evidence 跑 A、真实 Package 跑 B、真实 API 跑 C | 各人 + C |
| 4. 产品验收 | 提问 → 看到来源、讲解、字幕、配音、争议、术语、关联问题 → 能追问 | 三人 |

**注意**：模型输出有随机性，测试重点在**结构、引用、边界与逻辑约束**，不要要求 LLM 每次生成一模一样的文本。

---

## 7. 回归案例（固定五个）

| # | 问题 | 验什么 |
|---|---|---|
| 1 | 为什么飞机那么重，却能飞起来？ | 不同解释并存、反驳关系、争议保留 |
| 2 | 2000 元扫地机器人 石头和追觅哪个好 | 材料不足时不许强行下结论 |
| 3 | 什么是向量数据库 | 常见误解、定义、技术原理 |
| 4 | AI 是否会取代程序员 | 多方观点、未来预测的不确定性 |
| 5 | 量子纠缠是什么 | 复杂概念、类比、术语解释 |

**五个案例的输入输出要存档**，改代码后必须能重新跑出结构一致的结果。

---

## 8. 现状对照（2026-11-29）

> 开工前先看这张表，别重复实现已有的东西。

### 已实现且有测试

| 模块 | 文件 | 测试 |
|---|---|---|
| 数据契约 | `backend/models/` 5 个文件 | `test_models.py` `test_claim_evidence.py` |
| 检索规划 | `backend/retrieval/query_planner.py` | `test_query_planner.py` |
| 结果归一化 | `backend/retrieval/result_normalizer.py` | `test_normalizer.py` |
| 候选召回 | `backend/evidence/candidate_retriever.py` | `test_matcher.py` |
| 关系判断 | `backend/evidence/relation_classifier.py` | 同上（mock） |
| 匹配编排 | `backend/evidence/evidence_matcher.py` | 同上 |
| 旧版检索链路 | 已归档至 `archive/旧后端管线/` | 当前代码不引用，勿重新接入 |

**当前测试基线：114 passed**（`cd backend && python -m pytest tests -q`）

### 尚未实现（契约要求）

| 模块 | 负责人 | 说明 |
|---|---|---|
| `claim_extractor` | A | 从 Evidence 自动抽 Claim |
| `knowledge_builder` 等 | A | 组装 KnowledgePackage |
| `script_generator` 等 | B | 生成 Script |
| 前端播放器 | B | 现有 `archive/知鉴Search-原型/prototype/` 是旧版搜索界面 |
| `api/` `storage/` `services/` | C | 全新 |
| `frontend/`（React + Vite + TS） | B | 全新，从零搭建；`archive/知鉴Search-原型/prototype/` 仅作样式参考 |

### 前端技术路线的最终结论（变更过两次，以此为准）

| 时间 | 结论 | 原因 |
|---|---|---|
| 11-26 设计稿 | React + Vite | 播放器需要组件化与时间轴状态管理 |
| 11-29 上午 | 改用原生 JS | 顾虑 9–10 天重写风险 |
| **11-29 下午（最终）** | **React + Vite + TypeScript** | 功能清单已确定（播放器/三档/来源/术语/追问/关联），单文件撑不住；TS 能在编译期暴露契约不一致 |

**采用渐进式重写**：`archive/知鉴Search-原型/prototype/` 保留作样式参考，不继续加新功能，也不与 React 混合开发。

**三条附加约束**（不加会返工）：

1. TS 类型从 OpenAPI 生成，不手工维护（见 3.1）
2. C 分担前端脚手架：API client、类型生成脚本、Vite proxy、生产挂载配置
3. 生产路径定为 FastAPI 挂载 `dist/`，MVP 不用 react-router（见 3.2）
