# B-Q1 分析完整性展示 · 交付说明

> 阶段二 M1 / P0。目标：把「没查完」和「查完但证据不足」分开，不能让界面替 A 做事实判断。

## 一句话

分析完整性 ≠ 证据状态 ≠ 展示置信度，三个维度独立。本项只做第一个维度的展示，后两个原样透传。

## 数据来源

`GET /api/v1/generations/{task_id}/trace → data.budget.*`，六个字段：

| 字段 | 含义 |
|---|---|
| `analyzed` / `deferred` / `truncated` | 分析了几对 / 跳过几对 / 是否截断 |
| `per_claim_analyzed` / `per_claim_deferred` | 每条 Claim 的分析数 / 跳过数 |
| `claims_without_analysis` | 一条候选都没分析的 Claim |

trace 响应在 OpenAPI 中是 `unknown`（C 的 `ok()` 未声明 response_model），因此前端在 `src/types/trace.ts` 手工声明 `TraceBudget`，并用运行时检查 `normalizeBudget()` 归一化——非数字过滤、缺字段给零值。

## 判定规则与优先级

`judgeCompleteness(claimId, budget)` 输出四档，**强信号优先**：

```
未纳入本轮 > 尚未分析（零候选） > 分析未完成（truncated 且本 Claim 有 deferred） > 分析完成
```

零分析必须优先于 `deferred`：否则「一条都没查」会被弱化成「查了一部分」。

| 档位 | 证据状态标签 | 说明文案 |
|---|---|---|
| 分析完成 | 显示（证据不足/有支持证据/存在分歧…） | 无附加说明 |
| 分析未完成 | **显示**（已知证据仍可信） | 附「还有候选未完成分析，暂不能作为完整调查结论」 |
| 尚未分析 | **隐藏**（避免显示成「证据不足」） | 附「没有分析任何候选，不能显示成证据不足」 |
| 未纳入本轮 | **隐藏** | 附「本轮未纳入深度分析，不代表证据不足」 |

「未纳入本轮」取 `not_selected_claim_ids`，兼容 `claims_not_selected` / `excluded_claim_ids` 候选键（契约六-2 暂未列入该字段，属 A-Q1-a 输出）。

## 五条禁止（逐条落地）

| 禁止 | 实现保证 |
|---|---|
| 不重算 `evidence_status` | `judgeCompleteness` 签名只接 claimId + budget，拿不到证据状态 |
| 不把 pending mentions 当真实关系 | 本模块不读 claim_evidences / relation / review_status；pending 展示由 B2-1 负责 |
| 不新增 Schema 枚举 | 四档是 UI 展示档位，`STATUS_LABEL` 四状态原样不动 |
| 不把 `display_confidence` 当完整性 | 判定签名里没有置信度参数 |
| 不隐藏未分析 Claim | 判定只决定标签显隐，不改 `displayClaims()` 的列表成员 |

## 改动文件

- `src/types/trace.ts`（新）：`TraceBudget` 类型 + `normalizeBudget()`
- `src/components/knowledge/completeness.ts`（新）：四档判定、文案、优先级、预算摘要（纯函数）
- `src/api/generation.ts`：新增 `getTraceBudget(taskId)`
- `src/components/knowledge/ClaimCard.tsx`：接 `budget` prop，按档位显示标签
- `src/components/knowledge/ControversyPanel.tsx`：争议里的主张同样标注
- `src/components/knowledge/KnowledgePanel.tsx`：`?task_id=xxx` 时调真实 `/trace`，否则用 `src/mock/trace.json` 演示快照；结论区显示整体预算摘要
- `src/mock/trace.json`（新）：演示数据，覆盖四档
- `src/styles/knowledge.css`：完整性标签用赭石虚线框，与证据状态的实线下划线区分，未引入新颜色
- `tests/completeness.test.ts`（新）：20 项测试
- `package.json`：新增 `test:completeness`

## 验证

- `npm run test:completeness`：**20/20**（六种情况、优先级、边界、五条禁止、归一化）
- 回归：`test:source` 9/9、`test:display` 6/6、`check:types`、`build` 全通过
- 真实 HTTP 链路实测发现一个重要边界：**Mock 模式**下 `data.budget` 只有 `relations` 一个字段，契约六字段缺失（因为没跑真实分析，`build_report is None`）。前端归一化给出零值（`truncated=false`）→ 全部判为「分析完成」，不误标。real 模式下 `knowledge_builder` 会填入六字段。

## 六场景对照（arrange）

| 后端情况 | 前端表现 |
|---|---|
| 分析完成 + insufficient | 显示「证据不足」 |
| 分析完成 + supported | 显示「有支持证据」 |
| 分析完成 + disputed | 显示「存在分歧」 |
| per_claim_deferred>0 + truncated | 显示状态标签 + 赭石虚线「分析未完成」+ 说明 |
| claims_without_analysis | 隐藏状态标签 +「尚未分析」+ 说明 |
| A 输出未入选 | 隐藏状态标签 +「未纳入本轮分析」+ 说明 |

## 状态

未 commit / 未 push（按用户要求阶段末统一推送）。
