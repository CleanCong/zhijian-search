# A · 最终交付冲刺任务书

> 负责：知识处理与证据质量　｜　周期：Day 1–Day 2
> 原则：**以验收和修复为主，不扩功能**

## 一、目标

确保系统能从检索结果正确提取 Claim、关联 Evidence、区分 supports / refutes /
supplements / mentions，构建结构完整、来源可追溯的 KnowledgePackage。

本阶段不再扩大知识处理能力范围，重点是验证现有能力在真实问题下稳定输出。

## 二、任务

### A-1 知识包生成完整性（P0）

逐项检查真实生成的 KnowledgePackage：

```
1. Claims 是否正常生成，是否是明确的事实表达
2. Evidence 是否保留来源、原文引用、来源 URL
3. ClaimEvidence 是否正确区分四种关系
4. Claim 支持状态是否符合现有判定规则
5. disputed / insufficient 是否被正确保留
6. controversies 能否展示关键争议
7. analogy / glossary / related_questions 是否正常生成
8. Analogy.limitations 是否完整
9. 三个增强字段的引用 ID 是否都属于当前 Package
```

不新增算法；只有影响主流程或明显错误才修。

### A-2 知识增强质量（P0）

```
Glossary    是否来自包内有效材料，能否关联 Claim / Evidence
Analogy     是否有解释价值，是否明确适用范围与 limitations
Related     是否与主题相关，能否进入当前包内追问
底线        不得把 LLM 自行生成的内容伪装成已验证事实
```

### A-3 包内检索（P0）

检查 `backend/knowledge/question_retriever.py`：

```
1. 只用传入的 KnowledgePackage
2. 不查数据库、不发起全网检索
3. 返回的 Claim / Evidence / Controversy 必须属于当前 Package
4. 保留原始 ClaimEvidence relation
5. 不把 refutes / supplements / mentions 当成支持证据
6. 无匹配时正常返回空结果
7. 检索不到材料不得抛异常影响追问接口
```

词面检索相关性优化**不是本次交付前置条件**，不做大规模重构。

### A-4 真实问题验证（P0）

至少一个真实科普问题走完整包，建议沿用：
猫为什么喜欢钻纸箱 / 天空为什么是蓝色 / 飞机为什么能飞。

检查：内容基本正确、Claim 与 Evidence 关联合理、来源可追溯、
争议没有被错误消除、增强字段正常、追问所需材料能被召回。

### A-5 交付记录（P1）

更新 A 侧记录：检查了什么、用了哪个真实问题、修了什么、没修什么、
测试结果、已知限制与后续技术债。

## 三、验收标准

```
1. KnowledgePackage 能正常生成
2. Claim / Evidence / 关系数据无明显错误
3. 增强字段正常且有有效溯源
4. 包内检索不越界到其他 Package
5. 不把反驳或背景材料标成支持证据
6. 至少一个真实问题通过检查
7. A 侧交付记录完整
```

## 四、禁止

```
不重构检索系统
不重新设计 ClaimEvidence
不改 Schema v1.0 / 不加公共字段 / 不改字段语义
不为提高指标盲目调 Matcher 阈值
不新增语义检索系统
不影响已经通过的主流程
```

## 五、交付

代码（如有必要）+ A 侧验收记录 + 向 ABC 汇报：
知识包是否稳定 / 证据关系是否正确 / 包内检索是否正常 / 有没有阻塞演示的问题。

**评价标准是稳定交付，不是新增功能数量。**
