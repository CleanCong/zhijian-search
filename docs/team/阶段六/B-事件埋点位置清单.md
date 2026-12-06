# B-1 · 六类事件埋点位置与字段清单

> 负责人：B（冯——前端）　｜　2026-12-05
> 依据：`docs/team/阶段六/00-最终交付计划书.md`、`02-B体验与用户验证任务书.md`
> 状态：**清单完成，接线待请示**。接口实测已上线（见第二节），但按「先做能独立完成的部分」的指示，本步只落清单。

---

## 一、六类事件（触发时机 / 组件文件 / 建议字段）

| # | 事件名（锁定） | 触发时机 | 所在组件 / 文件 | 建议 props |
|---|---|---|---|---|
| 1 | `question_submitted` | 用户在首页提交问题、`createGeneration` 之前（校验通过才记，空串/生成中不记） | `frontend/src/App.tsx` → `submit()` | `depth`（固定 `beginner`）、`query_len`（trim 后字符数） |
| 2 | `explanation_opened` | 用户点「播放」把讲解从暂停切为播放的那一刻（切帧/切深度不算） | `frontend/src/components/player/Player.tsx` → 播放按钮 `togglePlay` | `scene_index`（当前帧 0-based）、`depth` |
| 3 | `source_viewed` | 用户展开来源列表的那一刻（观点卡的「查看来源」、争议观点的「看这一方的依据」都算） | `frontend/src/components/knowledge/ClaimCard.tsx` → `source-toggle`；`ControversyPanel.tsx` → `viewpoint-toggle` | `source_type`（按 URL 域名粗分：`zhihu` / `sohu` / `other`）、`evidence_id`（该条来源 ID） |
| 4 | `controversy_expanded` | 用户点开争议里某个观点的细节（「为什么被收起？点开看依据」/「看这一方的依据」） | `frontend/src/components/knowledge/ControversyPanel.tsx` → `viewpoint-toggle` | `controversy_id`、`viewpoint_count`（该争议的观点总数） |
| 5 | `followup_submitted` | 追问接口成功返回、答案被渲染时（提交即记会拿到未知 grounding，故以成功为准；未开放/失败不记） | `frontend/src/components/knowledge/QuestionPanel.tsx` → `run()` 成功分支 | `relation`（后端 `grounding`：evidence/inference/unknown）、`in_package`（`claim_ids.length > 0`） |
| 6 | `feedback_submitted` | 用户提交反馈成功时 | 新增 `frontend/src/components/knowledge/FeedbackPanel.tsx`，挂在 `KnowledgePanel` 末尾 | `rating`（可选 1–5）、`has_text`、`page`（`app`）、`category`、`text`（截断至 500 字） |

**计数口径说明**：`source_viewed` 记录「用户主动展开来源」的动作，不是渲染来源次数——避免把首屏已展开的证据误计为用户查看。

**`followup_submitted` 的语义偏差（必须知道，本次不改代码）**：

```
事件名     followup_submitted（提交追问）
实际计数   追问接口成功返回且答案被渲染的次数
不计入     未开放、接口失败、返回占位（placeholder）的提交
后果       该数字 ≠ 用户追问意愿 / 提交次数，而是「成功获得的追问答案数」
引用要求   任何地方引用此计数，都要写成「成功返回的追问」，
           不得表述为「用户追问了 N 次」
```

不改代码的理由：提交即记会拿到未知 `grounding`，丢失 `relation` 与 `in_package`
两个字段的信息量；改成「提交即记 + 成功再记」会让同一动作产生两条事件，反而更难解释。
若后续要测「追问意愿」，应新增独立事件（如 `followup_requested`），不与本事件合并。

---

## 二、接口实测（2026-12-05 14:xx）

```
POST /api/v1/events   → 200 + 信封 {success:true, data:{accepted:1, rejected:[], total:1}}
                         （任务书写的 202 由网关归一为 200 信封，前端只读信封）
GET  /events/summary?days=1 → by_event 计数可见
props 内自定义字段（depth/query_len）被接受；旧名 followup_asked 被归一为 followup_submitted
443 走邀请码网关（HTML 拦截页），8000 直连无需邀请码
```

### 上报约定（与 C 的契约保持一致）

```
event        六类白名单之一，不用已废弃的 followup_asked
session_id   前端生成的匿名随机串，不含任何可识别信息
task_id      从 URL / App 状态取，可为空
package_id   从 result.package 取，可为空
ts           Date.now() 字符串
props        自由对象，序列化后 ≤ 2KB；反馈正文截断 500 字
```

---

## 三、明确不做（硬约束）

```
不接 GA / Sentry / 友盟等第三方分析平台
不建用户账号体系、不采集 IP
不用 localStorage 另存一份事件（避免数据分叉）
不改 Schema v1.0、不动后端契约、不新增依赖
上报失败静默：fetch catch 掉，不弹错、不阻塞提问/播放/追问
不把 stage 级 Trace 误当用户行为事件
```

---

## 四、接线计划（待批准后执行）

1. 新增 `frontend/src/analytics/events.ts`：匿名 `session_id`、批量缓冲（≤20 条）、`fetch('/api/v1/events')`、`catch` 吞异常。
2. 按上表在 5 个现有组件 + 1 个新反馈组件挂调用。
3. 单测覆盖：事件白名单、props 体积、批量上限、上报失败不影响主流程。
4. 接线后打一遍六类事件，查 `events/summary` 看六个计数增长，回一句「已接」。
