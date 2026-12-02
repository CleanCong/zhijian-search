# B · 内容生成与前端播放器 · 任务书

> 生效 2026-11-29　｜　唯一交接对象：**Script + 前端播放器**
> 开工前必读：[`CONTRACTS.md`](../契约/CONTRACTS.md)（公共契约）。本文只讲你的活。

---

## 一、你负责什么

**一句话：拿到 A 的知识包，把它变成一段能看、能听、能点开来源的讲解。**

```
输入：KnowledgePackage（A 产出，自包含）
  ↓
你（后端）：生成 Script → Scene → TTS 音频
你（前端）：时间轴播放 + 来源展示 + 术语 + 追问 + 关联问题
  ↓
输出：用户看完能说"我明白了，而且知道这话从哪来"
```

---

## 二、你的目录

### 前端：React + Vite + TypeScript（全新搭建）

```
frontend/
├── index.html
├── package.json
├── vite.config.ts
├── tsconfig.json
└── src/
    ├── main.tsx
    ├── App.tsx
    ├── types/
    │   └── api.ts            ← 从 OpenAPI 生成，禁止手工编辑
    ├── api/
    │   ├── client.ts         统一请求封装（success/data/error）
    │   ├── generation.ts
    │   ├── knowledge.ts
    │   └── dialogue.ts
    ├── components/
    │   ├── player/           Player / Timeline / SceneViewer / PlaybackControls
    │   ├── knowledge/        ClaimCard / ControversyPanel / EvidencePanel / GlossaryPanel
    │   ├── dialogue/         QuestionPanel
    │   └── discovery/        RelatedQuestions
    ├── pages/                HomePage / ResultPage
    ├── hooks/                useGeneration / usePlayer
    └── styles/               global.css / player.css
```

**不上状态管理框架**，React Hooks + Context 足够。**也不上 react-router**——
只有两个页面，用状态切换即可（上了路由就要处理 SPA fallback，多一处出错点）。

### 后端：生成逻辑在你这边，但放在 backend/generation/

```
backend/generation/
├── script_generator.py      KnowledgePackage → Script
├── scene_generator.py       Script → Scene 数组
├── depth_adapter.py         三档策略
├── tts_adapter.py           按 Scene 分段合成
└── audio_manager.py         音频存储 + 时间轴重算
```

**生成逻辑绝不能进浏览器**：API Key 会暴露、无法缓存、也无法复用。

### 旧前端怎么处理

`archive/知鉴Search-原型/prototype/` 保留，**只作样式参考**（CSS 变量体系、配色已调过）。
不继续加新功能，也不与 React 混合开发。

**回退版本不是它**——旧版是搜索卡片，产品形态都不同。
真出问题时的回退是：React 版切到「只播不交互」的简版（关掉追问、术语、关联问题）。

---

## 三、任务清单

| # | 任务 | 交付物 | 验收标准 |
|---|---|---|---|
| **B1** | React 项目初始化 | `frontend/` 可跑 | `npm run dev` 正常启动，`npm run build` 能出 `dist/` |
| **B2** | TypeScript 类型 | `src/types/api.ts` | **从 OpenAPI 生成**，不是手写；`tsc --noEmit` 通过 |
| **B3** | API Client | `src/api/` | 能调通 C 的接口，统一处理 `success/data/error` |
| **B4** | 播放器组件 | `components/player/` | Scene 切换、播放暂停、进度控制、字幕跟随 |
| **B5** | 知识展示组件 | `components/knowledge/` | Claim（含证据状态标记）、争议、来源面板、术语 |
| **B6** | Script Generator | `backend/generation/script_generator.py` | 一档脚本结构合法，`end_ms > start_ms` |
| **B7** | Depth Adapter | `depth_adapter.py` | 三档从同一知识包生成，不重新检索 |
| **B8** | TTS Adapter | `tts_adapter.py` + `audio_manager.py` | 按 Scene 分段，产出 `audio_url` 和实测时长 |
| **B9** | 追问与关联问题 | `QuestionPanel` + `RelatedQuestions` | 追问返回文字，**不重新生成讲解** |
| **B10** | 前后端集成 | 全链路 | 用真实 API 数据完整跑通，不依赖 Mock |

---

## 四、开发顺序（第一天就把架子立起来）

```
第 1 天  ① React+Vite+TS 初始化，跑通 dev 和 build
         ② 手造 Mock KnowledgePackage（3 条 Claim / 1 争议 / 2 术语 / 3 关联问题）
         ③ 播放器页面骨架：能按时间轴切帧、字幕能走
         ← 这一步不要等 A，契约已经定死了

第 2 天  types/api.ts 生成 + API client + Home/Result 页面切换
第 3 天  Script/Scene Generator（后端），先出结构
第 4 天  三档深度适配 + 知识展示组件（Claim / 争议 / 来源）
第 5 天  TTS 适配 + 时间轴重算
第 6 天  切真实 API 数据 + 术语 + 关联问题
第 7 天  追问
第 8 天  音画联调（最容易超时的一天，留足缓冲）
```

**为什么第一天不等 A**：`CONTRACTS.md` 已经把 KnowledgePackage 和 Script 的字段写死。
按契约造假数据，做出来的播放器等 A 的包一到位就能接。等 A 做完再开工，8 天会压成 4 天。

---

### C 会分担的部分（你主动去要）

为避免你成为唯一瓶颈，下面这些由 C 负责，你需要时直接找他要：

| 内容 | 说明 |
|---|---|
| `vite.config.ts` 的 proxy 配置 | 开发时 `/api` 转发到 8000 |
| 生产挂载 | `backend/main.py` 挂 `frontend/dist` 到 `/app` |
| `gen:types` 脚本 | `package.json` 里的类型生成命令 |
| 后端 `/openapi.json` 可访问 | 保证类型生成能跑通 |

**你不要重复做这些**，否则两边各配一套，最后对不上。

---

## 五、你不负责什么

| 不负责 | 谁负责 |
|---|---|
| Claim 抽取、证据匹配 | A |
| KnowledgePackage 的业务构建 | A |
| 检索接口 | C |
| 任务数据库、后端任务状态 | C |
| 修改 `backend/models/` 的字段 | 三人确认 |

---

## 六、你对外只提供一个入口

```python
# backend/generation/script_generator.py
def generate_script(
    package: KnowledgePackage,
    depth: str,          # beginner | advanced | professional
) -> Script:
    """从知识包生成一档讲解脚本。

    保证：
    - 所有 claim_ids / evidence_ids 都能在 package 内解析
    - highlight_terms 全部来自 package.glossary
    - 时间轴字段是整数毫秒
    - 幂等：同样的输入两次调用，场景数一致
    """
```

---

## 六之二、你必须遵守的资源约束

详见 [`CONSTRAINTS.md`](../契约/CONSTRAINTS.md)。和你直接相关的两条：

### TTS 主选阿里云 CosyVoice v3-flash

| 项 | 内容 |
|---|---|
| 主选 | 阿里云百炼 CosyVoice v3-flash（国际部署区域） |
| 备选试听 | 火山引擎（新用户 1000 次免费） |
| Adapter 接口 | `synthesize(text, voice, options) -> AudioResult` |

**两个必须注意的点：**

1. **阿里云不等于已通过音质验收**。正式定型前，用同一份约 1000 字中文稿（含数字、英文缩写、术语、长句、问句）试听至少 2 种音色。
2. **新加坡区域没有免费额度**，不能把北京区域的额度算到香港部署上。价格与额度以控制台为准。

**换服务商时，不允许影响 Script / Scene / 前端播放器的任何字段。**

### LLM 调用上限：Script Generator 不在 6 次预算内

6 次预算分配给了 Planner(1) + Extractor(2) + Classifier(3)，**脚本生成不在其中**。

但这不是"随便调"的意思：

| 要求 | 说明 |
|---|---|
| 三档脚本各自生成 | 不共用一次调用（内容深度不同） |
| 换深度不重新检索 | 只重跑 Script Generator，不碰知识包 |
| 生成失败要有降级 | 不能因为一档脚本失败让整个任务挂掉 |

### Python 3.10

后端代码（`backend/generation/`）同样要在 3.10 下能跑。

---

## 七、四条不能越的线

### ① 不能改证据状态

知识包里 `evidence_status = "disputed"`，你可以在讲解里说"这事儿有分歧"，
但**不能改成 supported**，也不能在画面上只呈现一方。

### ② 不能删除争议观点

如果 A 标了 3 条争议，讲解里至少要有 1 帧提到"存在不同说法"。
把争议抹掉去换一个干净的结论，是这个产品最不该做的事。

### ③ 不能丢掉来源信息

每帧的 `evidence_ids` 必须原样传到前端。来源面板点开是空的，等于知识包白做了。

### ④ 时间轴不许两边各算各的

```
后端：recalc_timeline() 按音频实测时长算 → 写进 Script
前端：只读 start_ms / end_ms，不自己推算
```

**前端不许用"每帧固定 8 秒"这种假设。** 语速和停顿会让真实时长偏离，硬切必然错位。

---

## 八、三个容易踩的技术点

### ① 音频时长才是真相

```
narration: "想象有两枚神奇的硬币……"    估算 3 秒
实际合成出来                          4.2 秒

如果不按实测时长重排，后面的帧全部错位，越到后面偏得越多
```

### ② TTS 分段，不要整段合成

整段合成后再猜每句话对应哪个时间点，必然不准。
按 Scene 分别合成，每帧自带时长，前端直接排。

### ③ 视觉类型是受约束枚举

```
illustration / text / diagram / chart / formula / comparison
```

只支持这六种，前端按类型渲染预置组件。
**绝对不要让模型返回"画一段 SVG 动画"这种自由内容**，渲染不了，也没法保证安全。

---

## 八之二、播放器集成必须测的六种情况

### Scene.order 与时间轴的分工

先说清职责，再说测试：

| 函数 / 字段 | 职责 | 不做什么 |
|---|---|---|
| `Scene.order` | 逻辑播放顺序，0 起、唯一 | 不由时间轴推导 |
| `normalize_order()` | **显式调用**时按列表顺序重排为 0..n-1 | 不自动执行 |
| `assert_orders_valid()` | 检查 0 起、无重复、连续、与列表顺序一致 | **不修改任何数据** |
| `recalc_timeline()` | 按音频实测时长算 `start_ms` / `end_ms` | **不排序、不改 order** |

### 测试清单

| # | 场景 | 期望 |
|---|---|---|
| 1 | 已设 order 后调 `recalc_timeline()` | order **不变** |
| 2 | 列表顺序与 order 不一致 | **报错**，不静默排序 |
| 3 | order 重复（如 [1,1]） | 报错 |
| 4 | order 跳跃（如 [0,2]） | 报错 |
| 5 | 显式调 `normalize_order()` | 重排为 [0,1,...] |
| 6 | 调 `assert_orders_valid()` 失败 | 数据**原样不动** |

### 为什么这几条必须测

如果后端按**列表顺序**算时间轴、前端按 **order** 播放，两者不一致时：

```
字幕在第 3 帧，画面停在第 2 帧
→ 不会报错，只能靠眼睛发现
→ 而且每换一次问题就错一次，排查成本极高
```

所以宁可让它**在构造阶段就报错**，也不要生成一份看起来正常、实际错位的脚本。

---

## 九、每日交付什么

| 交付 | 形式 |
|---|---|
| 代码 | 提交到 `feature/frontend-player` 分支 |
| 页面 | 截图或 30 秒录屏（能看到播放、字幕切换、点开来源） |
| 数据 | 一份 Script JSON（真实生成或 Mock 都行，但结构必须合规） |

**每天 15 分钟同步时回答**：

1. 今天完成了什么？
2. Script 的字段有没有不够用？（不够用就提，别自己加字段）
3. 有没有卡住别人？
4. 明天需要 A 或 C 给什么？

---

## 十、开工第一天

1. 读 `CONTRACTS.md` 第 2.4 / 2.5 节（KnowledgePackage 与 Script 字段）和第 3.1 / 3.2 节（类型生成、路径约定）
2. `npm create vite@latest frontend -- --template react-ts`，跑通 `npm run dev`
3. 跟 C 要两样东西：后端 `/openapi.json` 可访问、`gen:types` 脚本
4. 手造一份假 KnowledgePackage（3 条 Claim、1 条争议、2 个术语、3 个关联问题）
5. 播放器骨架跑起来：能切帧、字幕能走

**第一天不求好看，只求"能按时间轴动起来"，且 `npm run build` 不报错。**
