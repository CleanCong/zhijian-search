# B · 内容生成与前端播放器 · 任务书

> 生效 2026-11-29　｜　唯一交接对象：**Script + 前端播放器**
> 开工前必读：[`CONTRACTS.md`](./CONTRACTS.md)（公共契约）。本文只讲你的活。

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

### 现状

```
prototype/                    ← 旧版搜索界面（原生 JS，约 900 行）
├── index.html                含完整样式体系（CSS 变量、移动端适配）
├── app.js                    API 封装、渲染、交互
└── 知鉴-Search-演示.html      单文件版
```

**这套东西可以搬，但不要直接在上面改。**

旧界面是"结论卡 + 材料列表"，新界面是"时间轴播放器"，结构差异太大。硬改会变成一坨。

**建议**：新建 `frontend/`，从 `prototype/` 里搬三样东西——
1. CSS 变量体系（配色、字号、圆角，已经调过）
2. `API_BASE` 推导逻辑（含移动端同源处理）
3. 加载动画的节奏感

其余重写。

### 你要新建的

```
backend/generation/
├── script_generator.py      ← 知识包 → 三档脚本
├── scene_generator.py       ← 脚本 → Scene 数组
├── depth_adapter.py         ← 深度策略（选材与展开方式）
├── tts_adapter.py           ← 按 Scene 分段合成
└── audio_manager.py         ← 音频存储 + 时间轴重算

frontend/
├── index.html
├── css/
│   ├── player.css           播放器
│   └── components.css       来源、术语、关联问题
└── js/
    ├── api.js               请求封装（统一 success/data/error）
    ├── player.js            播放控制
    ├── timeline.js          时间轴与字幕同步
    ├── source_panel.js      来源抽屉
    ├── glossary.js          术语高亮与解释
    ├── dialogue.js          追问
    └── app.js               装配
```

---

## 三、任务清单

| # | 任务 | 交付物 | 验收标准 |
|---|---|---|---|
| **B1** | Script Generator | `script_generator.py` | 知识包 → 结构合法的 Script，`end_ms > start_ms` |
| **B2** | Scene Generator | `scene_generator.py` | 每帧有旁白、字幕、视觉提示、`claim_ids` / `evidence_ids` |
| **B3** | 深度适配 | `depth_adapter.py` | 三档从**同一份知识包**生成，不重新检索 |
| **B4** | TTS 适配 | `tts_adapter.py` | 按 Scene 分段，产出 `audio_url` + `audio_duration_ms` |
| **B5** | 时间轴 | `audio_manager.py` | 用实测音频时长重算，`recalc_timeline()` 幂等 |
| **B6** | 播放器 | `player.js` `timeline.js` | 播放/暂停/进度/帧切换，字幕与音频对齐（误差 ≤0.5s） |
| **B7** | 来源展示 | `source_panel.js` | 点开看到：来源名、作者、标题、引用段落、原文链接 |
| **B8** | 术语交互 | `glossary.js` | 高亮词可点击，弹出释义 |
| **B9** | 追问 | `dialogue.js` | 返回文字或卡片，**不重新生成讲解** |
| **B10** | 关联问题 | 前端组件 | 展示 3 个，点击发起新任务 |

---

## 四、开发顺序（关键：先 Mock）

```
第 1 天  用假 KnowledgePackage 搭播放器骨架
         ← 这一步不要等 A。契约已经定死了，你按契约造数据就行
第 2–3 天 Script/Scene Generator（先出结构，后调质量）
第 4 天  三档深度适配
第 5 天  TTS 适配 + 时间轴重算
第 6 天  切真实 API 数据 + 来源/术语展示
第 7 天  追问 + 关联问题
第 8 天  音画联调（最容易超时的一步）
```

**为什么第一天不等 A**：契约（`CONTRACTS.md` 第 2.4/2.5 节）已经写死了 KnowledgePackage 和 Script 的字段。你按契约造一份假数据，做出来的播放器等 A 的包一到位就能直接接。

如果等到 A 做完才开工，B 线的 8 天会压成 4 天。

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

1. 读 `CONTRACTS.md` 第 2.4 / 2.5 节（KnowledgePackage 与 Script 字段）
2. 手造一份假 KnowledgePackage（3 条 Claim、1 条争议、2 个术语、3 个关联问题）
3. 用这份假数据把播放器骨架跑起来：能播、能切帧、字幕能走
4. 截图发群里，让 A 和 C 看看数据格式对不对

**第一天不求好看，只求"能按时间轴动起来"。**
