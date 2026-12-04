# M3 · A 交付记录

> 日期：2026-12-04　｜　范围：M3-1 知识包增强、M3-2 包内检索

## M3-1：知识包增强

`build_knowledge_package()` 在关系匹配后、`finalize()` 前生成预留字段，不修改
KnowledgePackage v1.0 Schema。

- Glossary、Analogy、RelatedQuestion 的生成输入仅包含当前包内有已采纳关系的
  Claim/Evidence；输出引用必须能映射回这些 ID，否则对应条目丢弃。
- `Analogy` 必须有非空 `limitations` 和有效 mappings；不满足时置空，不套用伪造模板。
- LLM 生成的问题标记 `source="llm"`，并在 reason 中记录 Claim/Evidence ID。
- 只有包内确实存在带知乎问题 ID、标题和 URL 的知乎证据时，才生成
  `source="zhihu_discovery"` 问题，并保留来源 URL。
- `KnowledgePackage.trace` 增加 `knowledge_enrichment` 记录，逐条关联内容、Claim ID、
  Evidence ID 和来源类型，便于核验溯源。模型调用失败或无有效来源时，保留空字段并在
  BuildReport warnings 中说明。

## M3-2：包内检索

公开入口：

```python
from knowledge import retrieve_for_question

context = retrieve_for_question(package, question)
# context.claims / context.evidence / context.controversies
```

检索只使用传入的完整 KnowledgePackage，不查询数据库或外网。结果对象均从当前包中选取；
相关 Claim 的原始 Evidence 一并组织，`supports` / `refutes` / `supplements` / `mentions`
标签保留在 `package.claim_evidences`，不在 A 的接口里重判。无词项匹配时返回空 context。
C 的 `PackageQuestionRetriever` 已接入该入口，并增加包内 ID 白名单过滤；答案生成与
grounding 判定仍由 C 负责。

## 验证状态

新增 `test_package_enrichment.py` 与 `test_question_retriever.py`，覆盖来源 ID 校验、
失败降级、Analogy 限制、知乎/LLM 来源区分、包内 ID 边界和空结果。执行命令：

```powershell
python -X utf8 -m pytest backend\tests\test_package_enrichment.py backend\tests\test_question_retriever.py -q
```

本次会话中 pytest 启动被沙箱拒绝读取全局 `pytest` 安装文件，故新增测试未能执行。
Python AST 语法解析和 `git diff --check` 已通过。

**真实模型生成验收尚未完成**：本次没有进行真实 API 生成调用，因此不附伪造的生成样例。
后续应在授权的运行环境执行一次真实 `build_knowledge_package()`，检查三字段内容及
`trace.items` 中所有 Claim/Evidence ID 均属于该包，并保存实际输出作为验收证据。
