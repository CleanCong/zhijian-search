# M3 · C 集成验收记录

> 日期：2026-12-04　｜　范围：M3-2 追问 API、M3-4 前后端集成
> 结论：**C 侧集成验收通过**，待 A/B/C 联合签认

## 一、三类 grounding 真实链路

真实生成一个包（`PIPELINE_MODE=real`，检索知乎 + 真实模型），
同一份包问三类问题：

```
包 kp_6398601541：17 条 Claim / 30 条 Evidence

为什么高原上煮不熟鸡蛋   → evidence   6 条 evidence ID + 5 条 claim ID
在拉萨用高压锅安全吗     → evidence   5 条 evidence ID + 3 条 claim ID
西藏有哪些著名寺庙       → unknown    两个列表为空，答案明说无法回答
```

inference 在真实包上不容易自然出现（关系大多被采信），
由单元测试覆盖：`test_insufficient_claim_is_not_evidence`、
`test_strong_claim_alone_is_inference`。

## 二、M3-1 三字段溯源核验

同一次真实生成：

```
Glossary   6 条，每条 related_claim_ids 均属于当前包
Analogy    1 条，limitations 非空（2 条），related_claim_ids 合法
Related    7 条 = 4 条 llm + 3 条 zhihu_discovery（带 URL）
溯源账本   14 条，渠道内 ID 越界 0 条
```

核验方式：逐条比对 `trace[].items` 里的 `claim_ids` / `evidence_ids`
与包内 ID 集合，不是看生成文本像不像。

## 三、接入时修的 A 侧问题（2 处）

```
FakeLLM.chat_json(**kwargs)
  与生产签名 chat_json(system, user) 不同形 → TypeError，
  A 的 4 个富化测试全部跑不起来。A 说本地 pytest 被沙箱拦了。

package_enrichment 的 `if len(found) >= 4`
  found 从未定义；seen_questions 只在 if 分支内定义，
  分支外的 _zhihu_questions 无条件引用 → raw_questions 不是 list 时 NameError。
```

两处都是实现细节错，不是设计问题，已就地修掉。

## 四、新增的一致性命中（真实链路暴露）

问「倒飞时升力怎么产生」：检索因词面重合捞到升力材料 → 判定 `evidence`，
模型却如实回答「没有足够依据」。徽章写「有依据」、正文写「没依据」。

修法：`_guard_grounding_consistency`，答案明说无法回答时把 grounding
降到 `unknown` 并清空 ID。**只降不升**，分类权威仍在 `GroundingDecider`。

连带修 `_fallback_answer`：evidence 分支原来返回「没有足够依据回答」，
等于自己把 evidence 打成自相矛盾。

## 五、前后端联调（开关打开）

```
真实浏览器（Edge + CDP），后端 DIALOGUE_ENABLED=1，前端 /app/?task_id=...

包内问题   → 徽章「有依据」，渲染 11 条来源
包外问题   → 徽章「暂无依据」，来源 0 条
网络        → 2 次 POST /questions，确实打到后端
```

脚本：`frontend/scripts/verify-dialogue.mjs`（零依赖，复用 `cdp.mjs`）。

## 六、遗留（不影响 M3 结论）

```
1. A 的检索按词面重合召回，相关性没有阈值。
   "倒飞" 能召回 "升力" 材料，靠一致性守卫兜住说 unknown。
   这是检索质量问题，不是安全问题，A 后续可跑相关度阈值。

2. M2 密钥轮换仍未确认。is_configured()=True 只说明 key 非空。
   真实 TTS 调用验证等负责人确认新 key 写入后再做。
```

## 七、验收结论

```
M3-1 三字段真实填充 + 溯源    通过（14 条账本 0 越界）
M3-2 包内追问 + 三分类        通过（evidence / inference / unknown 各自成立）
M3-3 交互展示                 B 自测 99 项 + 浏览器 7/7，C 复核通过
M3-4 前后端集成               通过（3/3）
回归                          后端 499 passed
```

**待办**：A/B/C 联合签认；M2 密钥闭环另算，不阻塞 M3。
