# M3 · B 侧（M3-3 交互展示）完成说明

> 完成：2026-12-04　｜　负责人：冯——前端
> 依据：`docs/team/阶段二/M3-任务分工-B.md`（冻结 91f365c）、`M3-总体设计与任务分工.md`
> 边界：**只展示，不生成答案、不拼接答案、不判定 grounding**；答案与分类全部由 C 的后端给出。

---

## 一、交付内容

| 文件 | 作用 |
|---|---|
| `frontend/src/components/knowledge/grounding.ts` | 三类 grounding 的标签/说明/样式映射 + 按 ID 从当前包内查证据/主张的纯函数 |
| `frontend/src/components/knowledge/AnswerView.tsx` | 按 grounding 分支渲染答案；inference 显式警示，unknown 不渲染任何证据 |
| `frontend/src/components/knowledge/GlossaryList.tsx` | 术语点开：definition 常显 + 关联 Claim 按 `related_claim_ids` 包内查表 |
| `frontend/src/components/knowledge/AnalogyPanel.tsx` | 类比点开：解释、映射、**limitations**、关联说法 |
| `frontend/src/components/knowledge/QuestionPanel.tsx` | 追问输入 → 真实 API；受功能开关保护；预填与重试 |
| `frontend/src/api/dialogue.ts` | `askQuestion` + `parseAskAnswer`：按冻结契约收窄响应，拒绝旧占位 dict |
| `frontend/src/components/knowledge/ClaimCard.tsx` / `ControversyPanel.tsx` | 证据原文 `<details>`、来源 URL 纯跳转；争议整体可折叠，双方观点保留 |
| `frontend/src/components/knowledge/KnowledgePanel.tsx` | 五项交互组装；health 开关；关联问题点击进入包内追问 |
| `frontend/src/styles/knowledge.css` | 追加交互样式，沿用既有主题变量，未引入新配色 |
| `frontend/tests/grounding.test.ts`（8 项）、`frontend/tests/m3-interaction.test.ts`（14 项） | 边界单测 |
| `frontend/scripts/verify-m3.mjs` | 真实浏览器 CDP 验收脚本（零依赖，不进运行时） |

---

## 二、五类交互（任务书第四节）

| 点击 | 实际展示 | 数据来源 |
|---|---|---|
| 术语 | 定义常显；点开看关联说法 | `GlossaryItem.definition` + `related_claim_ids` 包内查表 |
| 证据 | 关系标签、引文、可点开的来源 URL、`<details>` 原文 | `ClaimCard` / `ControversyPanel` 的 `getClaimEvidence()` |
| 争议 | 标题可折叠；每个 viewpoint 可展开看依据 | `Controversy.viewpoints`，两方都保留 |
| 关联问题 | 点击进入**当前包内追问**并预填；有 URL 时另给「查看原问题」纯跳转 | `RelatedQuestion.question` / `.url` |
| 追问提交 | 答案 + grounding 标签 + 可点开的证据/主张 | `POST /packages/{id}/questions` 响应 |

**来源 URL**：只用 `href + target="_blank" rel="noreferrer"`，没有 `onClick`、不发请求、不创建新检索任务。
**关联问题**：点击只写本地预填状态，不调用 `createGeneration`、不新建任务。

---

## 三、三种 grounding 的呈现（产品安全边界）

| 分类 | 标签 | 视觉 | 说明 |
|---|---|---|---|
| `evidence` | 有依据 | 墨绿实底标签 | 「答案由当前知识包内的证据直接支持」，列出可点开的证据 |
| `inference` | 推断 | 赭石虚框标签 + 整块虚线边框 | 固定警示语「这是基于已有材料的推断，不是已证实的事实。」；材料标注「仅供推断参考，并非原文结论」 |
| `unknown` | 暂无依据 | 中性灰，不用强调色 | 明说「当前知识包无法回答」，**不渲染任何证据**，避免相关材料被读成依据 |

**保守兜底**：grounding 缺失、空值或非法值一律按 `unknown` 呈现，绝不默认成「有依据」。
`parseAskAnswer()` 也做同一层防御：非法分类降级 unknown；`answer` 不是字符串（旧占位曾返回 dict）直接报协议错误，不渲染 `[object Object]`。

---

## 四、功能开关与后端状态（重要）

- `health.features.dialogue` 当前仍为 **false**（公网 `/api/v1/health` 实测），后端 `ask()` 仍是结构化占位（`placeholder=true`，answer 为说明文字）。
- `KnowledgePanel` 挂载时读 health；**读取失败或字段缺失也保持 false**。
- `QuestionPanel` 在 `enabled=false` 时：输入框可用（便于关联问题预填），提交只显示「追问功能尚未开放」，**不调用追问 API**，也不渲染答案。
- 因此本步完成的是「接线已就位 + 开关保护下可安全演示」，**不是已与真实答案服务联调**。C 完成 M3-2 真实答案并打开开关后，前端无需改代码即可显示真实回答。
- 前端 `src/types/api.ts` 是生成物，尚未包含 C 新提交的 `AskData` 强类型；`dialogue.ts` 按冻结契约自带 `AskAnswer` 形状，**没有手改生成物**。C 重新生成类型后可再决定是否替换，不影响当前行为。

---

## 五、验证结果

**类型 / 构建**：`check:types` 通过；`build` 通过（60 modules）。

**单测（10 组，全绿）**：
```
test:source 9   test:display 6   test:completeness 24   test:client 12
test:audio 8    test:audio-status 7   test:task-url 6   test:drift 5
test:grounding 8   test:m3 14        合计 99 项，0 失败
```

**真实浏览器（`frontend/scripts/verify-m3.mjs`，Edge + CDP，7/7 PASS）**：
```
PASS 术语可点开并展示关联说法（3 个术语，展开后出现关联说法）
PASS 类比可点开且显示「哪里不成立」
PASS 争议可点开收起且观点不丢失（2 个 viewpoint 保留）
PASS 证据可点开看原文与来源 URL（2 条来源、2 个链接、原文 details 可展开）
PASS 关联问题预填当前包内追问（输入框值等于问题文本）
PASS 开关关闭时不调用 API、不伪造答案（0 个 /questions 请求、0 个答案卡）
PASS 三种 grounding 样式已进入页面
```

---

## 六、任务书验收标准对照

| 标准 | 结论 |
|---|---|
| 五类交互都能点开并正确展示 | ✅ 浏览器 7/7 |
| 三种 grounding 在 UI 上明显区分 | ✅ 标签/颜色/文案/边框四重区分，单测 + 浏览器样式校验 |
| inference 不会被误认为事实 | ✅ 固定警示语 + 材料标注「并非原文结论」 |
| unknown 明确说明当前知识包无法回答 | ✅ 固定文案 + 不渲染证据 |
| 来源 URL 可跳转但不触发新检索 | ✅ 源码断言 + 浏览器 0 请求 |
| 关联问题进入包内追问 | ✅ 预填实测通过 |
| 现有回归测试全绿 | ✅ 99/99 |
| M2 播放器与 M1/M2 主流程不受影响 | ✅ 全量测试与构建通过；未改播放器/生成链代码 |

**未覆盖（诚实声明）**：真实答案服务尚未上线，因此未做 `evidence` / `inference` 两类答案的真实 API 联调目视验收；当前用纯展示组件按契约渲染，单测覆盖三态分支。开关打开后应再跑一次端到端联调。
