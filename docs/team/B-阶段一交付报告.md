# B · 阶段一交付报告

> 记录时间 2026-11-30　｜　对应提交：B 阶段一（单文件预览 `前端界面_单文件预览.html`）
> 定位：**历史记录，不覆盖**。后续对照用。

> ⚠️ 初版基于打包产物（175KB HTML）和截图的静态分析。
> 后拿到源码（commit `e227e8d`）复核，**修正了两处误判**，见文末「修正记录」。
> 仍然**没有运行项目**，所以交互行为未经实测。

---

## 一、交付概要

**阶段一要求的 B1–B4（播放器）已完成，B5（知识展示）也做了大半。提前进入了第二阶段的一部分。**

| # | 任务 | 状态 | 依据 |
|---|---|---|---|
| B1 | React 项目初始化 | ✅ 已确认 | Vite 打包产物，175KB 单文件 |
| B2 | TypeScript 类型 | ✅ 已确认 | 字段名与契约一致，不像手写猜的 |
| B3 | API Client | 🔶 **代码写了，页面没接** | `api/` 四个文件完整（client + generation/knowledge/dialogue），但 `App.tsx`、`KnowledgePanel.tsx`、`usePlayer.ts` 全部 `import` mock JSON |
| B4 | 播放器 | ✅ 已确认 | `useState` 管 depth / isPlaying / currentFrame 三个状态，有 seek、togglePlay、点进度条跳帧 |
| B5 | 知识展示 | 🔶 完成但有缺陷 | 术语、主要说法、争议、未解问题、关联问题都有，见第三节 |
| B6 | Script Generator | ❌ 未做 | 脚本数据是内嵌常量 |
| B7 | Depth Adapter | ✅ **前端部分做了** | 见下 |
| B8 | TTS | ❌ 未做 | 无音频元素 |
| B9 | 追问 | 🔶 占位 | 标注"追问功能即将接入" |
| B10 | 集成 | ❌ 未做 | 页面数据全部来自 mock |

### B7 的确认依据

本来怀疑只是切 tab 高亮，代码里是这样：

```js
const [t, n] = useState(e)      // t = 当前深度
const o = Bd[t]                 // 按深度取脚本
const s = o.scenes              // 整个场景数组换掉

onClick: () => e.changeDepth(r.key)
```

`Bd` 是三档脚本对象 `{beginner, advanced, professional}`，**切换时整个场景数组被替换**，不是只改高亮。

所以前端的三档切换是真实现了。只是数据来自内嵌常量，不是后端生成。

---

## 二、做得好的三处

**① 契约字段用对了**

「部分支持」这个标签说明读了 `display_confidence` 规则：

```
partially_supported → medium → 显示"部分支持"
```

没有自己发明"高可信/低可信"这类标签。

**② 争议不是罗列，是双栏对比**

左「压力差足以解释升力」、右「伯努利只是部分原因」，中间竖线分隔，右上角标「实际争议（dispute）」，并注明"不同说法并列展示，不做取舍"。

这个呈现方式比"列一堆观点"清楚得多。

**③ 承认没做完**

追问区直接标"追问功能即将接入"，关联问题标了来源（知乎已有问题 / AI 推荐）。

**没假装能用**，这点比做得多更值得肯定。

---

## 三、发现的问题

### P1 · 争议区显示「0 条材料」（字段用错）

**代码位置**（打包后）：

```js
viewpoints.map((s, c) => {
  const h = o(s.claim_ids)                    // 取 claim，对
  const p = s.claim_ids.map(_ => u.get(_))    // ← 拿 claim_id 去证据表查
        .filter(_ => !!_)                      // 全查不到，过滤成空数组
```

`u` 是 evidence 的 Map，传进去的却是 `claim_ids`。

**应该用 `s.evidence_ids`**。

数据是对的（mock 里两个 viewpoint 都挂了 evidence），渲染取错了字段。

→ 已归入 **B-F1**

### P1 · 低可信 Claim：争议区折叠了，主列表直接删掉了

这里要分开说，**B 做对了一半**。

**做对的部分**——争议卡片内的低可信主张是折叠，不是删除：

```tsx
// ControversyPanel.tsx:34
// 引用了低可信主张的一方默认收起，点开可看原因与来源。
{weak && <span className="weak-tag">支撑较弱 · 已收起</span>}
```

**有问题的部分**——「主要说法」列表直接用 filter 删掉：

```tsx
// KnowledgePanel.tsx:13
const mainClaims = data.claims.filter(c => c.display_confidence !== 'low')
```

**最严重的情况**：一条 `display_confidence === 'low'` 的 Claim，如果**没有被任何争议引用**，就两处都看不到——既不在主列表（被 filter 掉），也不在争议卡片里（没被引用）。

用户完全不知道它存在。

而这恰恰是最该让用户看到的：系统自己承认"这条证据不足"。

→ 已归入 **B-F2**。修复时要覆盖「孤儿低可信 Claim」这种情况。

### P1 · 争议只渲染第一条

```tsx
data.controversies[0]
```

多条争议时只显示第一条。飞机案例只有 1 条所以没暴露，换成扫地机器人会出问题。

→ 已归入 **B-F2**

### P1 · API client 写完了，但页面没用它

初版报告写的是"完全没接 API"，**这是误判**，源码里 `api/` 四个文件是完整的：

```
frontend/src/api/client.ts        BASE = '/api/v1'，统一响应处理
frontend/src/api/generation.ts    建任务 / 查状态 / 取结果 / 切深度
frontend/src/api/knowledge.ts     取知识包 / 关联问题
frontend/src/api/dialogue.ts      追问
```

`generation.ts` 里还用了 OpenAPI 生成类型：

```ts
type CreateGenerationRequest = components['schemas']['CreateGenerationRequest']
```

**问题在于页面没用它**：

```tsx
// App.tsx:6
import scriptData from './mock/script.json'
// KnowledgePanel.tsx:1
import packageData from '../../mock/package.json'
// usePlayer.ts:2
import scriptData from '../../mock/script.json'
```

所以现状是：**接口层就绪，视图层还挂在 mock 上**。

接上去需要补的是运行时逻辑，不是接口封装：轮询、加载态、错误态、切深度调接口。

→ 已归入 **B10**（不是 B3）

### P2 · 类型与后端有偏差

| 字段 | 前端 | 后端 |
|---|---|---|
| `Evidence.url` | `string` | `string \| null` |
| `ClaimEvidence.relation` | 缺 `mentions` | 四值 |
| `ClaimEvidence.confidence` | `number` | `number \| null` |
| `EvidenceStatus` | 用了 `unsupported` | 实际是 `insufficient` |

→ 已归入 **B-F3**

### P2 · 控制条右侧有一行不明小字

截图里「第 1 / 3 帧」右边飘着一行灰字"一架几十吨重的飞机，为什么能飞起来"。

像是调试信息没清掉，或某个辅助说明错位。**需要 B 确认是否有意为之。**

---

## 四、测试与验证情况

**没有收到测试文件，也没有运行记录。** 所以：

| 项 | 状态 |
|---|---|
| 单元测试 | ❓ 未知 |
| `npm run build` 是否通过 | ❓ 未知（但能产出 dist，说明大概率通过） |
| `npm run check:types` | ❓ 未知 |
| 交互是否真能用 | 🔶 只看了静态截图，没点过 |

**这一项需要在阶段二补齐**——没有测试的代码，改起来不敢动。

---

## 五、阶段的真实进度判断

```
代码量：一个 175KB 的打包产物（源码规模未知）
实际能力：能展示静态知识包 + 三档切换 + 播放器骨架
不能做的：接后端、生成脚本、播放音频、追问
```

**用一句话概括：界面和接口层都做了，只是还没接上。**

补充：B 自己的交付说明（`progress/B/阶段一-B1-B4-交付说明.md`）写得清楚，
包括 B3 的四次联调记录（health / 建任务 / 轮询 / 取结果）。这份说明比本报告更可信，
因为它来自实现者。本报告的价值只在于**从外部挑出实现者自己没注意到的语义问题**。

这符合阶段一的定位（先出可见成果），所以**不算延误**。但阶段二必须把 B3、B6 补上，否则页面永远是演示品。

---

## 六、遗留项清单（带入阶段二）

| 项 | 对应任务 |
|---|---|
| 争议渲染取错字段 | B-F1 |
| 低可信 Claim 被过滤 | B-F2 |
| 争议只显示第一条 | B-F2 |
| 类型与后端不一致 | B-F3 |
| API client 已写、页面未接入 | B10 |
| 播放器用全局时间轴 | B-F5 |
| 无测试 | 全阶段补齐 |
| 那行不明小字 | 待 B 确认 |

---

## 七、给 B 的一句话

播放器和知识展示的**视觉完成度超出预期**，三档切换也是真的。

但三个 P1 问题（争议字段用错、低可信被过滤、只显示第一条争议）都指向同一件事：**展示层对"证据状态"的理解还不够细**。

这不是写代码能力的问题，是契约里那几个字段的语义还没有真正吃透。建议在动手 B6 之前，先把 `CONTRACTS.md` 第 2.2–2.3 节再读一遍——B6 要处理的就是同一批字段。


---

## 八、修正记录

拿到源码（`e227e8d`）后复核，修正了两处判断：

| 项 | 初版判断 | 修正后 | 依据 |
|---|---|---|---|
| `types/api.ts` | 手写类型 | **openapi-typescript 自动生成** | 文件头有 `auto-generated` 声明 |
| API Client | 完全没做 | **写了 4 个模块，页面未接入** | `api/*.ts` 完整，但三个组件 import mock |

**误判原因**：初版只能 grep 打包产物，`/api/v1` 在压缩后被拆散，`fetch` 也只搜到 Vite 的 polyfill。

**教训**：打包产物的静态分析不能作为"有没有实现"的判据。
以后这类判断要拿到源码再做，或者直接问 B。

其余判断（争议渲染取错字段、低可信被过滤、只显示第一条争议、四类型偏差）**在源码中仍成立**——这几处在未改动的组件里。
