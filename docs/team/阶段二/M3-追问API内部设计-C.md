# M3-2 · C 追问 API 内部设计

> 2026-12-04　｜　C 的执行设计（不是公共契约）
> 公共契约见 [`M3-总体设计与任务分工.md`](M3-总体设计与任务分工.md) §2.3
> 状态：骨架设计，**等 A 的检索接口稳定后接入**

---

## 一、三条硬原则

```
1. 先判定 grounding，再让模型组织答案
   不让模型先写答案再自报标签

2. 模型只组织语言，不决定分类
   分类由 C 的结构校验决定

3. 检索到的 Evidence ≠ 支持答案的 Evidence
    refutes 的证据不能算 evidence
    insufficient / disputed 的 Claim 不能包装成确定事实
```

---

## 二、文件与职责

```
backend/
├── api/
│   ├── schemas/
│   │   └── generation.py        改 AskData / AskResponse 为强类型
│   └── routes/
│       └── knowledge.py         ask() 改为调 QuestionAnswerService
│
├── services/
│   └── question_service.py      新增：三个类都在这里
│
└── tests/
    └── test_question_service.py 新增：grounding 判定测试
```

**不新增公共 Schema，不改 KnowledgePackage v1.0。**

---

## 三、强类型响应

替换现有 `AskData.answer: dict` 占位：

```python
class Grounding(str, Enum):
    EVIDENCE = "evidence"
    INFERENCE = "inference"
    UNKNOWN = "unknown"


class AskData(BaseModel):
    answer: str                          # 不是 dict
    grounding: Grounding
    evidence_ids: list[str] = []
    claim_ids: list[str] = []
    # 保留旧字段兼容前端过渡，M3-4 完成后移除
    sources: list[dict] = []
    need_more_retrieval: bool = False
    placeholder: bool = False
```

`AskRequest` 已有 `question`，足够；`depth` 保留但追问不使用。

---

## 四、三个内部组件

### 4.1 `PackageQuestionRetriever`

```python
class PackageQuestionRetriever:
    """调 A 的能力，取回包内材料。A 未交付时用空结果降级。"""

    def retrieve(
        self, package: KnowledgePackage, question: str
    ) -> RetrievedContext: ...
```

```python
@dataclass
class RetrievedContext:
    claims: list[Claim]
    evidence: list[Evidence]
    controversies: list[Controversy]
```

**从 A 对齐的调用约定**：

```python
retrieve_for_question(package, question) -> RetrievedContext
```

校验（C 侧做，防 A 的实现越界）：

```
· 返回的 ID 必须属于当前 package
· supports / refutes / supplements / mentions 关系必须保留
· 找不到材料返回空结果，不伪造
· 不重新查数据库、不触发全网检索
```

### 4.2 `GroundingDecider`（纯函数，最重要的部分）

```python
def decide_grounding(
    ctx: RetrievedContext,
    package: KnowledgePackage,
) -> GroundingDecision:
    ...
```

```python
@dataclass
class GroundingDecision:
    grounding: Grounding
    allowed_evidence_ids: list[str]        # 语义：支持答案的证据
    allowed_claim_ids: list[str]
    refuting_evidence_ids: list[str]       # 只写 Trace，绝不进响应
    background_evidence_ids: list[str]     # supplements / mentions，只写 Trace
    reason: str                            # 写 Trace，不返回前端
```

`evidence_ids` 的语义是「支持答案的证据」。所以反驳材料和背景材料
都不能出现在这里 —— 否则前端会把反驳材料展示成支持依据。两类材料
仍保留在判定结果里，只用于 Trace 排查「明明有材料为什么不是 evidence」。

**判定顺序**（确定性规则，不调模型）：

```
① 找出 supports 关系且 review_status=accepted 的 ClaimEvidence
   → 对应 Evidence 加入 allowed_evidence_ids

② 若 allowed_evidence_ids 非空
   且对应 Claim 的 evidence_status 不是 insufficient / disputed
   → EVIDENCE

③ 否则若「推断依据」实打实存在 → INFERENCE
   依据只认两种：
     · 至少一条被采信的 supports / refutes / supplements 关系
     · Claim 自身 evidence_status 是 supported / partially_supported
   allowed_claim_ids = 这些 claim_id
   allowed_evidence_ids 必须为空 —— 推断没有「支持答案的证据」，
   交给模型的只有 Claim，反驳/背景材料留在 Trace

④ 否则（检索到东西，但没有一条能当依据）→ UNKNOWN
   两个列表为空
```

**「检索到 Claim」不等于「有推断依据」**（2026-12-04 定）：

```
关系全是 pending        → UNKNOWN     未核对的材料不能包装成推断
只有 mentions           → UNKNOWN     提到过不等于支持或反对，只能作背景
Claim 是 insufficient /
disputed 且无采信关系    → UNKNOWN     主张自己就没被采信，不能当依据
Claim 状态 supported    → INFERENCE   生成阶段已采信过这条主张，
                                      主张本身算包内材料
```

这条口径的理由：`Claim.evidence_status` 默认就是 `insufficient`，
所以「有 Claim」在真实数据里可能只意味着抽取到了一句未经核对的话。
把这种情况说成 inference，等于用「推断」的措辞掩盖「没有依据」——
和 `unknown` 要表达的诚实恰好相反。

**两种必防的坑**：

```
坑一：检索到 Evidence，但它 refutes 答案
       → refutes 关系不进 allowed_evidence_ids，也不进响应 evidence_ids
       → 不能判 EVIDENCE
       → 有支持也有反驳时，evidence 只认支持材料，反驳材料记入 Trace

坑二：Claim 本身 insufficient 或 disputed
       → 不能包装成确定事实
       → 最多 INFERENCE，且 reason 写清
```

### 4.3 `QuestionAnswerService`

```python
class QuestionAnswerService:
    def ask(self, package_id: str, question: str) -> AskData:
        pkg = get_package(package_id)            # 不存在抛 TASK_NOT_FOUND
        ctx = self.retriever.retrieve(pkg, question)
        decision = decide_grounding(ctx, pkg)     # 先判定
        answer = self._compose(question, decision, ctx)   # 后生成
        self.trace.record(...)
        return AskData(
            answer=answer,
            grounding=decision.grounding,
            evidence_ids=decision.allowed_evidence_ids,
            claim_ids=decision.allowed_claim_ids,
        )
```

**`_compose` 只做语言组织**：

```
输入   问题 + 已被允许的 evidence/claim + grounding 类型
输出   自然语言答案

约束   · UNKNOWN 必须明说"当前知识包没有足够依据"
       · INFERENCE 必须带推断措辞（"基于现有材料可推测…"）
       · 不得引入 decision 之外的证据
```

### 4.4 `QuestionTraceService`

```
记录   package_id / question / grounding / evidence_ids / claim_ids / 耗时
与 M2 逐帧音频 Trace 同构，便于排查"为什么这题判成 inference"
```

---

## 五、调用关系

```
POST /packages/{id}/questions
        │
        ▼
api/routes/knowledge.py::ask()
        │
        ▼
QuestionAnswerService.ask()
        ├── get_package()
        ├── PackageQuestionRetriever.retrieve()  ──→ A 的 retrieve_for_question
        ├── decide_grounding()                    ← 纯函数，确定性
        ├── _compose()                            ← 模型只组织语言
        └── QuestionTraceService.record()
        │
        ▼
AskData(answer, grounding, evidence_ids, claim_ids)
```

---

## 六、测试清单

`tests/test_question_service.py`：

```
【契约】
[ ] AskResponse 响应含 grounding / evidence_ids / claim_ids
[ ] grounding 是三值枚举，不接受 cached_evidence

【evidence】
[ ] supports + accepted + claim 非 insufficient → EVIDENCE
[ ] evidence_ids 都是包内有效 ID

【inference】
[ ] 有相关 Claim 但无支持性 Evidence → INFERENCE
[ ] claim_ids 非空

【unknown】
[ ] 空 ctx → UNKNOWN，两个 ID 列表为空
[ ] 答案明确说"没有足够依据"

【坑一：反驳证据】
[ ] 只有 refutes 关系 → 不判 EVIDENCE

【坑二：弱 Claim】
[ ] claim.evidence_status=insufficient → 最多 INFERENCE
[ ] claim.evidence_status=disputed     → 最多 INFERENCE

【越界防护】
[ ] A 返回包外 ID → C 过滤掉
[ ] A 抛异常 → 降级 UNKNOWN，不 500
[ ] package 不存在 → TASK_NOT_FOUND

【Trace】
[ ] 每次追问都有记录，含 grounding 和耗时

【回归】
[ ] 现有 baseline 全绿（不固定数量）
```

---

## 六点五、功能开关（M3-4 集成）

前端靠 `health.features.dialogue` 决定是否放出追问入口，B 的 UI 严格按这个值：
false 时不发请求，也不伪造答案。

后端原来硬编码 `False`，和 TTS 之前那个毛病一样 —— 服务能用，前端仍报没开。
现在改成读环境变量：

```
DIALOGUE_ENABLED=1   打开（默认 0，关闭）
```

**为什么不直接默认打开**：A 的包内检索还没接入，此时追问对任何问题都会
诚实返回 `unknown`。功能是真实的，但没有价值；更糟的是会让验收误以为
「追问能用了」。等检索接入并通过三类验证后再打开，改环境变量即可，不动代码。

**开闸规则**（2026-12-04 确认）：

```
① A 检索未接入                    → 默认关闭
② A 检索接入                      → 测试环境打开，跑 evidence / inference / unknown 三类验证
③ 三类通过 + 前端联调通过          → 演示/生产显式设置 DIALOGUE_ENABLED=1
```

**打开也不等于放开**：即使开关为 1，遇到检索异常、材料不足、关系未采信，
仍然必须返回 `unknown`。开关控制的是「入口开不开」，不是「能不能编答案」——
后者由 GroundingDecider 决定，和开关无关。

## 七、和 A 的交接点

**一个函数，四个约束**：

```python
retrieve_for_question(package: KnowledgePackage, question: str) -> RetrievedContext
```

```
✓ 输入是当前完整 KnowledgePackage
✓ 返回 ID 属于当前 Package
✓ 保留 supports / refutes / supplements / mentions 关系
✓ 找不到返回空，不伪造

✗ 不查数据库
✗ 不全网检索
✗ 不自行判 grounding（那是 C 的活）
```

A 只要把这个函数稳定下来，C 就能独立推进 API，不用等三个知识字段全部完成。

**C 侧的 ID 校验不只查归属**：

```
只查 ID 属于当前包 → 不够
  上游可以返回合法 ID 配一个被改过的对象，
  比如把 evidence_status 从 insufficient 改成 supported，判定就会误判成 evidence

做法：检索结果只当作 ID 清单，对象一律从 package 白名单重新取
```

所以 A 返回的 Claim / Evidence 对象内容 C 不会直接采信，只有 ID 有用。
A 那边不用为此做额外处理，按正常结构返回即可。

---

## 八、实现顺序

```
1. 强类型 AskData / AskResponse        ← 先定契约形态
2. GroundingDecider + 测试             ← 最核心，纯函数好测
3. PackageQuestionRetriever 空实现     ← 让 API 骨架能跑
4. QuestionAnswerService + Trace
5. ask() 路由接线
6. 等 A 的 retrieve_for_question → 替换空实现
7. 包内 / 推断 / 包外三类问题验证
```

**第 2 步先做**：grounding 判定是确定性规则，不依赖 A，也不依赖模型。

---

## 九、一句话

> 先把"什么算有依据"写成代码，再让模型说话。
> 这样 `evidence / inference / unknown` 才是产品约束，不是模型自报的标签。
