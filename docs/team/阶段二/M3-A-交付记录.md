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

**真实模型生成验收由 C 在集成阶段完成**（A 交付时未执行，此处补记）：

```
时间     2026-12-04 23:3x
运行     C 侧集成验收，PIPELINE_MODE=real（真实知乎检索 + 真实模型）
提交     5e5bae4（A 的 8cdc905 之后）
知识包   kp_6398601541，17 条 Claim / 30 条 Evidence
结果     Glossary 6 条、Analogy 1 条（limitations 2 条）、Related 7 条
         （4 条 llm + 3 条 zhihu_discovery 带 URL）
溯源     trace[0].items 共 14 条，Claim/Evidence ID 越界 0 条
```

也就是说：A 交付时「未跑真实生成」属实，但该缺口已在 C 的集成验收中补上，
不是遗留项。结论见 `M3-C-集成验收记录.md` 第二节。

另外，C 在接入时修了本目录两个实现 bug（`FakeLLM.chat_json` 签名、
`len(found)` 未定义 + `seen_questions` 作用域），细节见 C 的集成记录第三节——
所以上面「本次未能执行测试」的那 4 个用例现在是通过状态。

## H1 交付冲刺复验交接（2026-12-05）

**状态：新的真实包尚未生成；本节是验收交接，不代表 H1 真实包通过。**

检查了 A 冲刺任务书、M3-A 原交付记录、C 的真实链路记录与 M3 集成验收记录，
并检查当前包内检索、Claim 状态计算和增强字段溯源实现。用户指定的复跑问题为
「猫为什么喜欢钻纸箱」；本次没有可报告的新 `package_id`，也没有生成或提交包文件。

当前工作区缺少 `backend/.env` 和知乎 CLI，`ZHIHU_ACCESS_SECRET`、
`DEEPSEEK_API_KEY` 未配置，因此没有执行真实检索/模型生成。历史参考包仍是
`kp_6407973743`，不能当作本次新包验收结果。已有文档对该历史包的镜头数记录为
7；Glossary 数量在演示路径记为 7、用户交接描述为 8，需以实际包数据复核。

### 四项交接确认

1. **Claim / Evidence / 关系与状态：未对新包验收。** 现有规则会将已采纳的
   `refutes` 保留为 disputed 的依据、无已采纳支持时保留 insufficient；但本次没有
   新包数据可核对实际数量或确认两种状态未被消除。
2. **增强字段引用 ID：未对新包验收。** 新包不存在，无法逐项核对 Glossary、
   Analogy（含 limitations）及 Related Questions 的引用 ID。不得将 M3 另一包
   `kp_6398601541` 的溯源结果移作本包结论。
3. **包内检索和关系标签：代码级测试通过，真实包复验待做。** 检索入口只接收当前
   `KnowledgePackage`，返回包内对象；原始四类关系保留在
   `package.claim_evidences`。定向测试验证了 supports / refutes / supplements /
   mentions 四类标签及空结果，但没有新真实包可做检索抽样。
4. **演示阻塞：** 当前工作区无法完成“新真实包”这一项 H1 验收（缺少本地真实运行
   配置与知乎 CLI）。这不等于已部署的历史演示包失效；联调若要求展示新包，须由接手人
   配置好本地环境、重新运行并补齐本节实测结果。

### Matcher 与本次范围

C 的 2026-12-05 真实链路记录指出：每个 Claim 约有 5–7 条关系停在
「未采纳（待复核或已排除）」，仅记入 notes、不计入状态。演示和交接均不得声称
「所有候选都分析过」。本次未改 Matcher、状态规则或置信度阈值。

技术债 D7（词面召回可能带回泛化材料，由一致性守卫在模型明确答不了时降为 unknown）
未处理；没有为相关性指标调阈值，也没有改动检索主流程。

### 离线验证及接手事项

在 `backend` 目录执行：

```powershell
python -X utf8 -m pytest tests\test_package_enrichment.py tests\test_question_retriever.py tests\test_knowledge_builder.py -q
```

结果：**18 passed**。这只验证离线回归，不代替真实生成验收。本次没有代码修复；
没有修改 schema、字段语义、Matcher 或检索相关性。

接手人需在本机安全配置 `backend/.env` 并安装/配置知乎 CLI（勿把密钥提交到仓库），
重新生成「猫为什么喜欢钻纸箱」的真实包；随后保存本次包的实际交付物，并按上面四项
记录 ID、Claim / Evidence / 关系与状态统计、增强字段引用核验、检索返回及演示问题。
