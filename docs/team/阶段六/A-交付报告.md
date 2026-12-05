# A · 阶段六交付报告

> 日期：2026-12-05　｜　范围：阶段六执行基准 01-A（包内追问检索、20 对关系抽检）

## 交付

1. **A-1 检索相关度修复**：包内检索加入中文停用词短语/单字处理、至少 3 个 token
   重合（短 query 按 token 数降阶）及最低分数 0.5。阈值由两份已保存真实包的相关改写
   与主题词误召回分布确定。改动前后同题对照见 [A-1 检索对照](./A-1检索对照.md)。
2. **A-2 关系质量抽检**：按任务书抽 refutes 1、supplements 2、supports 17；逐项记录
   Claim、Evidence 引文、包内模型关系及 rationale、人工判断和原因。抽检中确认两条
   `supplements` 实际直接支持 Claim，已对 classifier prompt 做限定边界修订；完整记录见
   [A-2 关系抽检](./A-2关系抽检.md)。
3. **M3 边界保持**：`retrieve_for_question(package, question)` 仍只在传入包内检索并返回
   Claim/Evidence/Controversy；关系不重判、四种 relation 原样保留。A 不生成最终答案、
   不判 grounding；不查数据库、不做全网检索。

## 测试

阶段六全量后端回归：`523 passed, 1 skipped`（另有 Starlette/httpx deprecation warning）。
跳过项为 `tests/test_audio_probe.py:139`，原因是可选开发依赖 mutagen 未安装；
本次测试由当前工作区实际执行。

## M3-1 真实生成与溯源证据

本机没有 `backend/.env`，也未配置本次实时生成凭据；因此本次没有声称新跑过真实模型。
仓库已有 C 侧真实链路验收记录：包 `kp_6398601541`（17 Claim / 30 Evidence）真实模型生成
Glossary 6 条、Analogy 1 条（2 条 limitations）、RelatedQuestion 7 条（4 `llm` +
3 `zhihu_discovery` 且带 URL）；trace 账本 14 项，Claim/Evidence 越界 0。
该记录及逐项核验口径见 [M3-C 集成验收记录](../阶段二/M3-C-集成验收记录.md) 第二节。
这是已有真实运行证据，不冒充本次重新生成；当前 M3 富化/检索离线定向回归通过。

## 限制与后续

- 两份阶段六真实包关系数量高度偏斜；20 对抽样不是自然分布，不能据此报 production
  macro-F1 或充分验证 refutes。
- 检索仍为词面评分。高词面重合的非支持材料不能靠此阈值完全识别；结果只组织包内材料，
  grounding 仍由既有 `GroundingDecider` 负责。
- 当前无模型凭据，prompt 规则修复尚未通过真实模型重跑验证；被抽检的两个原包仍保留
  `needs_review` 及原始关系，未被本次人工审计回写。
- 不覆盖早期 A 规划中的 MDE、语义/混合检索对照、质量验收器等范围；本期冻结的
  01-A 任务书明确只要求 A-1 与 A-2。

## A-3 / A-4 固定离线复核

4. **A-3 Claim 排序**：在相关度过滤后，把包内存在 accepted `supports` 关系的候选作为同分/近分排序优先项；支持状态本身不构成有效支持。固定包原问题由 `cl_b1_001` 被截断改为入选，仍返回 8 条；两个对照问题未被该 Claim 污染。排序前后完整 ID、被换出的 `cl_b2_013` 和筛选设计见 [A-3 排序修复](./A-3排序修复.md)。
5. **A-4 可疑 refutes**：复核 `cl_b2_001` 的来源原文及 `ev_zh_0029` 的反向表述后，结论是关系分类有依据；争议来自 credibility 全空导致的来源同权准入风险。本次未改固定包、抽取或关系；完整链路和范围说明见 [A-4 复核结论](./A-4-refutes复核结论.md)。

A-3 定向排序及追问 API 回归：`8 passed`。A-3/A-4 本轮全量回归为 `523 passed, 1 skipped`；C 负责固定任务的真实环境复验。
