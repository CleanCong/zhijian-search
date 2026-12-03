# M1 · 核心能力（已验收）

> 验收日期：2026-12-02
> 依据提交：`52d1e41`
> 测试基线：**426 passed**
> 结论：**M1 核心主链路通过**

---

## 一句话结论

产品链路已由前端真实驱动整个任务生命周期，真实结果贯通知识展示、脚本和播放器。

```
用户输入 → POST /generations → 轮询 → GET /result
        → KnowledgePanel + Player → 音频播放
```

**不再是「后端能跑」，而是「用户能用」。**

---

## 这个目录里有什么

| 目录 | 内容 | 什么时候看 |
|---|---|---|
| [`任务书/`](任务书/) | A / B / C 三份，下发时的任务拆分 | 想知道当初怎么分的责 |
| [`规范/`](规范/) | A2-1 标注规范 | 扩充标注集时对照 |
| [`交付/`](交付/) | A 的交付报告与整改收尾 | 想看 A 当时交了什么 |
| [`评审/`](评审/) | M1 评审报告、B 的 M2 并行开发评审 | 想看问题清单 |
| [`验收/`](验收/) | 验收归档、接口变更说明 | **最终结论看这里** |

**只看一份的话**：看 [`验收/验收归档.md`](验收/验收归档.md)。

---

## 六项验收结果

| 项 | 结果 |
|---|---|
| I1 任务创建与轮询 | ✅ |
| I2 知识包构建（finalized） | ✅ |
| I3 Trace 完整性 | ✅ |
| I4 Script 无悬空引用 | ✅ |
| I5 任务状态正确 | ✅ |
| I6 音频 200 / Range 206 | ✅ |
| B5 前端真实数据驱动 | ✅ |
| 类型契约（OpenAPI 生成） | ✅ |

---

## 这一轮修掉的东西

四个语义错误，全是同一类：**把正常业务信息当成了失败信号**。

```
① pkg.warnings 污染状态      「N 条关系未采纳」→ partial_failed（错）
② 检索摘要污染状态           「3 查询×2 渠道」→ partial_failed（错）
③ planner 降级被当失败       LLM 失败后规则兜底成功，仍是 partial_failed（错）
④ 预算截断被当渠道失败       计划 5 次执行 4 次全成功 → partial_failed（错）
```

**统一规则**（已写进代码注释）：

```
会让用户拿不到完整结果吗？
  会   → warnings（partial_failed）
  不会 → notes（只是信息）
```

---

## 带进 M2 的遗留

| 项 | 谁在跟 |
|---|---|
| 真实 TTS 供应商 | C（M2 主线） |
| Matcher supplements F1 0.286 | A（M2 主线） |

**这两项不阻塞 M1 验收**，M2 里作为主线推进。

---

## 回归基线

```
backend/tests/test_acceptance.py    6 个用例
```

这 6 个守着 M1 定下来的语义，**M2 改动后必须仍全绿**：

| 用例 | 守什么 |
|---|---|
| `test_cache_hit_marks_reused_not_missing` | 缓存命中要标 `cache_reused` |
| `test_cache_hit_still_returns_full_result` | 命中缓存不能返回空包 |
| `test_result_has_everything_frontend_needs` | 前端字段一个不少 |
| `test_audio_url_playable` | 音频 200 + Range 206 |
| `test_completed_implies_empty_warnings` | `completed` 与 warnings 不自相矛盾 |
| `test_notes_do_not_affect_status` | 只有 notes 时状态必须 completed |

---

## 一条留给后来人的话

> **不要只看 `status: completed`。**
>
> 那个字段的含义是「用户能拿到完整结果」，不是「流程没报错」。
> 这两件事在这一轮被反复混淆过四次。
