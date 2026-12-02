# 给 A / C 的 M2 对齐问题清单

> 提交人：B（前端 / 生成侧）　｜　时间：2026-12-02
> 背景：队长 M1 审查允许 B 并行启动不依赖 A 的 M2，但进入 A/B 集成前须先收口下列字段与规则。
> 用途：**可直接转发到群里**，请 A / C 在对应条目下给结论；未答复前 B 不修改脚本选片规则，不把兼容字段升级为正式契约。

---

## 0. 一句话结论

B 现在只做四项独立工作（Client 健壮性 / Scene Generator / TTS Adapter + Mock / 播放器音频同步准备）。
以下六项需要 A / C 拍板；其中 **Q1–Q4 会阻塞 A/B 集成**，Q5–Q6 需要在真实 Trace 与音频联调前确认。

| 编号 | 问题 | 主答人 | 阻塞 |
|---|---|---|---|
| Q1 | `not_selected_claim_ids` 的正式字段名、位置、是否带原因 | A + C | 前端正式契约、B-Q1 |
| Q2 | `claims_without_analysis` 是否允许非空；与契约「必须为空」冲突 | A + C | B-Q1 判定规则 |
| Q3 | 未纳入 / 尚未分析 / 分析未完成的 Claim 是否进 Script，怎么讲 | A | B2-5 / B2-6 规则修改 |
| Q4 | professional 档是否仍默认全选 Claim | A | 三档脚本行为 |
| Q5 | 真实 task_id 下 Trace 失败的展示口径 | A + C | B-Q1 降级修复 |
| Q6 | 未分析 Claim 是否配音；音频元数据字段 | A + C | B2-8 / 播放器同步 |

---

## Q1 · `not_selected_claim_ids` 的正式契约

**现状（B）**

- `frontend/src/types/trace.ts::normalizeBudget()` 同时兼容三个候选键：
  `not_selected_claim_ids` / `claims_not_selected` / `excluded_claim_ids`。
- 契约 `接口契约清单.md` 第六之二节六-2 **没有列入**该字段；B-Q1 说明里已标注「A-Q1-a 输出，属前端兼容」。
- 前端文案固定为「未纳入本轮分析」，但不显示原因。

**需要确认**

1. 正式字段名最终是什么？是否就是 `not_selected_claim_ids`？
2. 放在哪里：`trace.data.budget` 里，还是 KnowledgePackage / MatchReport / BuildReport？是否多处同名字段并存？
3. 类型是否为 `list[claim_id]`？是否附带未纳入原因（例如并行的 `not_selected_reasons: dict[claim_id, str]`），还是复用 `errors`？
4. C 是否会在 OpenAPI 里给 trace 声明 `response_model`？目前接口在 OpenAPI 中是 `unknown`，B 靠手写类型 + 运行时归一化。
5. 上述三个候选键确认后是否废弃？B 可以保留兼容读取，但文档不再称其为契约。

**B 建议默认**：以 `trace.budget.not_selected_claim_ids` 为正式字段，原因用可选 `not_selected_reasons`；兼容键保留但标记 deprecated。

**答复状态**：待 A / C 确认。

---

## Q2 · `claims_without_analysis` 是否允许非空

**现状（契约与实现冲突）**

- 契约六-2 写：`claims_without_analysis` = "一条候选都没分析的"（括号里又写「必须为空」）。
- 但 B-Q1 任务书明确要求区分「尚未分析」，且 `frontend/src/components/knowledge/completeness.ts` 已按
  `claimId in claims_without_analysis → not_analyzed` 实现。
- 队长要求不能把「没查完」显示成「查了但证据不足」，所以这个列表不能简单消失。

**需要确认**

1. 真实降级 / 预算截断运行中，这个列表是否可能非空？
2. 若契约强制其为空，则「尚未分析」由哪个字段表达？是否要求 B 用 `per_claim_analyzed[id] == 0` 自行判断？
   ——注意任务书明令 **B 不得自己算**，所以希望由 A / C 直接给显式列表。
3. 若列表非空，是否同时要求 `truncated=true`？优先级如何（B 现在按「未纳入 > 尚未分析 > 分析未完成 > 分析完成」）？

**B 建议默认**：允许非空，保持显式列表；B 只读取、不重算。契约括号里的「必须为空」改为「正常完成时应为空；降级时允许非空」。

**答复状态**：待 A / C 确认。

---

## Q3 · 未纳入 / 尚未分析 / 分析未完成的 Claim 怎么进 Script

**现状（B）**

- `backend/generation/depth_adapter.py` 只按 `evidence_status` 决定语气，不读 `trace.budget`。
- 只有 `supported` 用确定语气；`disputed / partially_supported / insufficient` 已改为「转述 + 状态标注」。
- 但这些规则**没有覆盖**「这条 Claim 根本没被深度分析」的情况。

**风险（队长点名）**

> professional 档默认选全部 Claim（`chosen = claims`），会把未纳入 / 尚未分析的说法生成成仿佛经过验证的结论。

**需要确认**

1. 三类 Claim（未纳入本轮 / 尚未分析 / 分析未完成）是否允许进入 Script？
2. 若允许进入：旁白与字幕必须怎样标注？B 暂定：
   - 未纳入本轮 / 尚未分析：只作为「抽取阶段的说法」转述，字幕带状态标注，**不与 supported 并列成结论**；
   - 分析未完成：可讲当前已知证据，但必须附「还有候选未查完，暂非完整结论」。
3. 若不允许进入：如何避免用户误以为这些 Claim 被隐藏？是否需要一帧「本轮未纳入深度分析的说法」说明？
4. 争议帧里如果一方未分析，是否保留双方并标注，还是只保留已分析一方并说明另一方未查？

**B 建议默认**：不隐藏、讲成转述并显式标注；不改 A 的证据状态。**在收到答复前不改脚本选片规则。**

**答复状态**：待 A 确认。

---

## Q4 · professional 档是否仍默认全选 Claim

**现状（B）**

- `depth_adapter.py` 三档选片：beginner 取共识，advanced 取机制类前三条，**professional 取全部 Claim**。
- 这意味着 A 未纳入深度分析的 Claim 会被 professional 档全量讲出。

**需要确认**

1. professional 是否坚持「全部 Claim」？还是改为「只讲完整分析的 Claim + 一帧说明未分析的部分」？
2. 如果保持全选，是否接受 Q3 的标注方案作为兜底？
3. 三档共同约束「不改 Claim 状态 / 不改证据关系 / 不改争议结论」继续有效？

**B 建议默认**：保持三档语义差异，但选片时区分「分析完成」与「未完成/未纳入」；具体以 Q3 结论为准。

**答复状态**：待 A 确认。

---

## Q5 · 真实 task_id 下 Trace 失败的展示口径

**现状（B，待修）**

- `frontend/src/components/knowledge/KnowledgePanel.tsx`：
  `useState(demoBudget)` 用演示快照初始化；`getTraceBudget()` 失败时 catch 里保留演示快照。
- 真实任务 Trace 请求失败时，会拿 demo 数据判断真实 Claim 的完整性——队长判定这是必须修的问题。

**需要确认**

1. 是否认可统一文案：**「完整性状态暂不可用」**？还是用「分析完整性暂无法确认」等更准确表述？
2. Trace 失败时是否允许继续显示包内的 `evidence_status`（证据状态由 A 给出），但隐藏所有完整性标签？
   B 倾向：允许显示证据状态，但明确提示「本轮分析完整性无法确认」，不声称已查完。
3. C 是否可给 trace 失败一个可区分的错误码 / `request_id`，便于前端展示和追踪？目前前端只拿到通用错误对象。
4. 无 `task_id` 的演示模式（含 `?demo=display`）继续使用随包 mock trace，是否可接受？B 假设可以，并严格限定「有真实 task_id 时绝不回退 demo」。

**B 侧状态（2026-12-02）**：已按建议文案实现——有 `task_id` 且 Trace 失败 → 不回退 demo，显示「完整性状态暂不可用」，隐藏逐条完整性标注；证据状态仍照常显示。若 A/C 确认不同表述，改一处常量即可。

**答复状态**：待 A / C 确认文案与错误码。

---

## Q6 · 未分析 Claim 是否配音 / 音频元数据

**现状（B）**

- B2-8 尚未实现；契约 B-3 定义 `synthesize(text, voice, options) -> AudioResult { audio_url, duration_ms, format }`。
- 责任分层已确认：B 写调用逻辑和分段策略，C 管账号、存储、URL；AccessKey 不进前端、不进 Git。

**需要确认**

1. 未纳入 / 尚未分析的 Claim，如果按 Q3 进入 Script，是否允许配音？
   B 建议：只给「说明帧」配音，不给未分析说法配权威语气旁白；无音频模式仍可完整显示文字。
2. 音频元数据字段是否按 `Scene.audio_url` + `Scene.audio_duration_ms` 落库？是否还需要 `voice` / `status` / `retry_count`？
3. C 提供的音频 URL 是否支持 Range 请求与可访问的前端域名（契约 M0 决策 3：`/media/audio/{audio_id}`）？

**答复状态**：待 A / C 确认。

---

## B 在答复前的冻结边界

- 不改 `script_generator.py` / `depth_adapter.py` 的选片与状态语气规则；
- 不把三个兼容候选键写成正式契约，也不删（避免打断 Mock 演示）；
- 不按 `per_claim_deferred` 自行重算 `evidence_status`；
- 只推进不依赖 A 的四项：B2-4、B2-7、B2-8（Local/Mock）、播放器音频同步准备；
- Q5 的 Trace 失败降级属于「展示诚实」修复，不依赖字段契约，文案确认后即可动手。

---

## 回复登记表（请 A / C 直接填）

| 编号 | 结论 | 负责人 | 日期 |
|---|---|---|---|
| Q1 |  |  |  |
| Q2 |  |  |  |
| Q3 |  |  |  |
| Q4 |  |  |  |
| Q5 |  |  |  |
| Q6 |  |  |  |
