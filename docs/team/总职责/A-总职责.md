# A · 知识提取与组织 · 任务书

> 生效 2026-11-29　｜　唯一交接对象：**KnowledgePackage**
> 开工前必读：[`CONTRACTS.md`](../契约/CONTRACTS.md)（公共契约）。本文只讲你的活，契约不重复。

---

## 一、你负责什么

**一句话：把一堆来源材料，变成一份能讲清楚"哪些事有证据、哪些有争议、哪些还不知道"的知识包。**

```
输入：Evidence 列表（已由 C 的检索层准备好了）
  ↓
你：抽 Claim → 定关系 → 找争议 → 组包
  ↓
输出：KnowledgePackage（完整、自包含、可追溯）
```

B 拿到你的包就能生成讲解，不需要再回来问你任何问题。**做不到这一点，说明包不完整。**

---

## 二、你的目录

### 已经有的（不用重写，直接用）

```
backend/evidence/
├── candidate_retriever.py   ✅ 候选召回（多信号打分，Top-N）
├── relation_classifier.py   ✅ 批量调模型判关系（12 对/批）
└── evidence_matcher.py      ✅ 编排 + 校验 + 置信门槛
backend/tests/test_matcher.py ✅ 已覆盖主要边界
```

这三个文件是这次评审前搭好的，**关系判断的链路已经通了**。
你的活是往上游接 `claim_extractor`，往下补 `knowledge_builder`。

### 你要新建的

```
backend/evidence/
├── claim_extractor.py       ← 从 Evidence 抽原子 Claim
├── claim_merger.py          ← 同义合并、限定条件保留
├── conflict_detector.py     ← 找真正对立的说法
└── coverage_checker.py      ← 哪些主题没被覆盖

backend/knowledge/
├── knowledge_builder.py     ← 组装 KnowledgePackage
├── consensus_analyzer.py    ← 共识与未解问题
├── analogy_generator.py     ← 核心类比
├── glossary_generator.py    ← 3–5 个术语
└── related_question_generator.py

backend/tests/
├── test_claim_extractor.py
├── test_conflict_detector.py
└── test_knowledge_builder.py
```

---

## 三、任务清单

| # | 任务 | 交付物 | 验收标准 |
|---|---|---|---|
| **A1** | Claim Extractor | `claim_extractor.py` | 能从真实 Evidence 自动抽出原子 Claim，每条带 `origin_evidence_ids` |
| **A2** | Claim 合并与去重 | `claim_merger.py` | 同义命题可合并；**不同限定条件或相互冲突的命题绝不合并** |
| **A3** | Matcher 接自动 Claim | 改造 `evidence_matcher` 调用 | 自动抽出的 Claim 能正常匹配关系，不需要手工构造 |
| **A4** | Evidence Validator | `evidence_validator.py` | 校验 ID 存在、`evidence_quote` 能在原文中找到、独立来源计数正确 |
| **A5** | Conflict Detector | `conflict_detector.py` | 能发现针对**同一命题**的支持与反驳；不把不同角度的解释误判为冲突 |
| **A6** | Coverage Checker | `coverage_checker.py` | 能指出哪些 Claim 缺证据、哪些主题没覆盖到 |
| **A7** | Knowledge Builder | `knowledge_builder.py` | 组装出完整 KnowledgePackage，能通过 `finalize()` 和 `assert_ready()` |
| **A8** | Consensus Analyzer | `consensus_analyzer.py` | 输出当前共识 + 未解问题，**不强行合成唯一结论** |
| **A9** | 辅助生成 | 三个 generator | 1 个类比、3–5 个术语、3 个关联问题 |
| **A10** | 端到端 | A 侧测试 | 五个回归案例全部走自动提取，不允许手工构造 Claim |

---

## 四、开发顺序（别跳步）

```
1. A1 Claim Extractor        ← 先让它能抽出东西，哪怕不准
2. A2 合并与去重              ← 抽出来一堆重复的，先收拾干净
3. A3 接 Matcher              ← 关系链路复用现成的，不用重写
4. A4 Validator               ← 开始较真：引用能不能验证
5. A5 Conflict Detector       ← 争议识别，这是产品差异化的核心
6. A7 Knowledge Builder       ← 组装
7. A8/A9 共识、类比、术语、关联  ← 补全内容
8. A10 五案例全链路
```

**为什么 Claim Extractor 必须最先做**：没有它，后面所有环节都只能吃手工数据，测出来的东西不代表真实效果。

---

## 五、你不负责什么

| 不负责 | 谁负责 |
|---|---|
| 知乎 / 全网接口调用 | C（检索层已就绪） |
| FastAPI 路由 | C |
| SQLite 表与 Repository | C |
| 讲解脚本生成 | B |
| 前端展示 | B |
| 公共契约的修改 | 三人确认，C 维护 |

**特别提醒**：`backend/models/` 是公共契约，你可以读、可以提修改建议，但**不要私自改字段**。要加 `topic` / `scope` / `qualifiers` 这类字段，先跟 C 说。

---

## 六、你对外只提供一个入口

```python
# backend/knowledge/knowledge_builder.py
def build_knowledge_package(
    evidences: list[Evidence],
    query: str,
) -> KnowledgePackage:
    """从材料构建完整知识包。

    保证：
    - 返回的包已 finalize，assert_ready() 能通过
    - 所有 claim_ids / evidence_ids 都能在包内解析
    - 争议、共识、未解问题都已填充（可为空列表，但不能缺字段）
    """
```

C 调这个，B 消费结果。**不要在入口里返回半成品或随意拼的 dict。**

---

## 六之二、你必须遵守的资源约束

详见 [`CONSTRAINTS.md`](../契约/CONSTRAINTS.md)。和你直接相关的两条：

### LLM 调用上限：Claim Extractor 只有 2 次

```
一次生成任务的 6 次预算里，你占 2 次
```

意味着：

| 要求 | 说明 |
|---|---|
| 30 条 Evidence 分**两批**，每批约 15 条 | 一次调用处理全部会超 token |
| 两批都必须输出结构化 Claim | 且带 `origin_evidence_ids` |
| 某批失败可重试一次 | 但占用你剩余的额度，总量不能超 2 次 |
| 失败的那批要如实记录 | **不能假装抽取完成** |

### Trace 必须记这些

C 会把这些写进技术抽屉，你需要上报：

- 每批的调用次数
- 输入 Evidence 数、输出 Claim 数
- 失败批次数
- 是否触发预算截断（比如第三批没跑）

### Python 3.10

你的代码必须在 3.10 下能跑。提交前自查：

```bash
python --version
python -m compileall backend
python -m pytest backend/tests -q
```

---

## 七、最容易做错的四件事

### ① 把手工 Claim 当成抽取器的"标准答案"

这是最危险的一条。

```
❌ 错误做法：拿"机翼上下表面压力差产生升力"当标准答案，
           让抽取器往这个答案上靠

✅ 正确做法：让抽取器从 Evidence 自己抽，
           人工只检查"抽出来的对不对、漏了什么"
```

**如果先有答案再抽，你测的是自己的一厢情愿。**

### ② 为了让界面好看而合并不同的命题

```
❌ "2000 元档差距不大" 和 "差距不大" 合并成一条
   → 用户以为所有价位都差不多，实际上 4000 元档差距很明显

✅ 保留限定条件，它们是两条 Claim
```

### ③ 把"不同角度的解释"判成"争议"

```
❌ 有人说"压力差产生升力"，有人说"反作用力产生升力"
   → 判为 refutes，其实两者都对，是同一现象的两个描述

✅ 判为 supplements（互补解释），不是对立
```

这个坑我在飞机案例里踩过，`relation_classifier` 的 prompt 里已经写了反例，但**冲突检测是另一层**，你还要再防一次。

### ④ 共识写成一堆漂亮但没依据的话

```
❌ consensus: ["飞机能飞是因为科学原理"]     ← 正确但没用

✅ consensus: ["cl_0001", "cl_0004"]        ← 指向具体 Claim，可追溯
```

按契约，`consensus` 存 **claim_id**，不存文本。

---

## 八、每日交付什么

不要只说"今天写了 XX 模块"，要有能检查的东西：

| 交付 | 形式 |
|---|---|
| 代码 | 提交到 `feature/claim-extractor` 分支 |
| 测试 | `python -m pytest backend/tests -q` 的输出 |
| 真实运行结果 | 至少一个真实问题的中间产物（抽出的 Claim 列表 / 关系判断结果） |

**每天 15 分钟同步时回答四个问题**：

1. 今天完成了什么？
2. 输出接口有没有变？
3. 有没有卡住别人？
4. 明天需要谁给什么？

---

## 九、开工第一天

1. 读懂 `CONTRACTS.md` 第 2 节（数据契约）
2. 跑一遍现有测试，确认基线是 114 passed
3. 用 `data/raw/day1/evidence_from_search.json` 里的 16 条真实 Evidence，试着抽 3 条 Claim
4. 把抽出来的结果发群里，让 C 和 B 看看格式对不对

**第一天不求准，只求跑通格式。**
