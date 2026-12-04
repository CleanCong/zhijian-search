"""M3-2 追问服务编排。

## 职责边界（C 唯一答案生成逻辑）

    A  只提供包内检索 retrieve_for_question()，不给答案
    B  只展示，不拼答案
    C  这里：检索 → grounding 判定 → 组织答案 → Trace

## 最重要的顺序

    先 decide_grounding()，再 compose_answer()

模型拿到的材料已经是「被允许引用的」，它没有机会自己挑证据、
也没有机会自报 grounding 标签。

## A 未交付时

Retriever 返回空 context → grounding=UNKNOWN → 答案明说无法回答。
不伪造、不报错、不阻塞 API 骨架先跑通。
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from api.schemas.generation import AskData
from knowledge.question_retriever import retrieve_for_question
from llm_client import LLMError, default_client
from models.knowledge import KnowledgePackage
from services.question_grounding import (
    Grounding,
    GroundingDecision,
    RetrievedContext,
    decide_grounding,
)
from services.store import get_package
from storage.repositories import trace_repo


# ---------------- Retriever：A 的包内能力 ----------------

class PackageQuestionRetriever:
    """调 A 的包内检索能力。

    A 的接口约定：

        retrieve_for_question(package, question) -> RetrievedContext

    结果仍由本地 package 对象提供，关系标签保留在 package.claim_evidences。
    """

    def retrieve(self, package: KnowledgePackage, question: str) -> RetrievedContext:
        context = retrieve_for_question(package, question)
        claim_ids = {claim.claim_id for claim in package.claims}
        evidence_ids = {evidence.evidence_id for evidence in package.evidence}
        controversy_ids = {item.controversy_id for item in package.controversies}
        claims = [claim for claim in context.claims if claim.claim_id in claim_ids]
        evidence = [item for item in context.evidence if item.evidence_id in evidence_ids]
        included_claim_ids = {claim.claim_id for claim in claims}
        included_evidence_ids = {item.evidence_id for item in evidence}
        controversies = [
            item for item in context.controversies
            if item.controversy_id in controversy_ids
            and set(item.claim_ids).issubset(claim_ids)
            and set(item.evidence_ids).issubset(evidence_ids)
            and (
                set(item.claim_ids) & included_claim_ids
                or set(item.evidence_ids) & included_evidence_ids
            )
        ]
        return RetrievedContext(claims=claims, evidence=evidence, controversies=controversies)


# ---------------- Trace ----------------

@dataclass
class AskTrace:
    request_id: str
    package_id: str
    question: str
    grounding: Grounding
    evidence_ids: list[str]
    claim_ids: list[str]
    refuting_evidence_ids: list[str]
    background_evidence_ids: list[str]
    duration_ms: int
    reason: str


class QuestionTraceService:
    """记录追问的四要素：问了什么、依据是什么、判成什么、花了多久。

    与 M2 逐帧音频 Trace 同构 —— 出问题时能回答
    「为什么这题判成 inference 而不是 evidence」。
    """

    def record(self, trace: AskTrace) -> None:
        trace_repo.add(
            task_id=trace.package_id,
            stage="question_answer",
            status=trace.grounding.value,
            duration_ms=trace.duration_ms,
            detail={
                "request_id": trace.request_id,
                "question": trace.question[:200],
                "grounding": trace.grounding.value,
                "evidence_ids": trace.evidence_ids,
                "claim_ids": trace.claim_ids,
                # 反驳材料不进响应，但排查时要知道它存在
                "refuting_evidence_ids": trace.refuting_evidence_ids,
                # 背景材料（supplements / mentions）同样不进响应，
                # 但「明明有材料却判成 unknown / inference」时要能看出它确实被检到过
                "background_evidence_ids": trace.background_evidence_ids,
                "reason": trace.reason,
            },
        )


# ---------------- 答案组织 ----------------

_SYSTEM_PROMPT = """你在回答用户针对一份知识包的追问。

硬性规则：
1. 只能使用下面提供的「允许引用材料」，不得引入外部知识。
2. 材料的 grounding 类型已经由程序判定，你不要输出任何分类标签。
3. 用简洁中文回答，不要复述规则，不要说"根据材料"。
4. unknown 情况必须明确说"当前知识包没有足够依据回答这个问题"。
5. inference 情况必须用推断措辞（"基于现有材料可以推测…"），不得表述为已证实事实。
6. 标注为 insufficient / disputed 的 Claim 只是待验证线索，不得写成确定结论。
7. 材料中没有的内容不要补充，宁可少说。
"""


def _material_text(decision: GroundingDecision, ctx: RetrievedContext, pkg: KnowledgePackage) -> str:
    """只拼被允许引用的材料 —— 模型看不到其他内容。"""
    lines: list[str] = []

    claim_by_id = {c.claim_id: c for c in pkg.claims}
    evidence_by_id = {e.evidence_id: e for e in pkg.evidence}

    for cid in decision.allowed_claim_ids:
        claim = claim_by_id.get(cid)
        if claim:
            lines.append(f"[Claim {cid}] {claim.claim_text}（证据状态：{claim.evidence_status}）")

    for eid in decision.allowed_evidence_ids:
        ev = evidence_by_id.get(eid)
        if ev:
            lines.append(f"[Evidence {eid}] {ev.title}：{ev.content[:400]}")

    if not lines:
        lines.append("（没有可引用的材料）")

    return "\n".join(lines)


def _compose_answer(
    question: str,
    decision: GroundingDecision,
    ctx: RetrievedContext,
    pkg: KnowledgePackage,
) -> str:
    """模型只组织语言，分类早已定好。LLM 不可用或失败时确定性降级。"""
    if decision.grounding == Grounding.UNKNOWN:
        return "当前知识包没有足够依据回答这个问题。"

    client = default_client()
    if not client.available:
        # 无 key 时不编造，按当前 grounding 给最小确定性回答
        return _fallback_answer(decision)

    material = _material_text(decision, ctx, pkg)
    hint = {
        Grounding.EVIDENCE: "这些材料直接支持答案，请据此简洁作答。",
        Grounding.INFERENCE: "这些材料只能支持推断，务必用推断措辞，不要说成事实。",
        Grounding.UNKNOWN: "没有依据，必须明说无法回答。",
    }[decision.grounding]

    try:
        return client.chat(
            _SYSTEM_PROMPT,
            f"问题：{question}\n\n允许引用的材料：\n{material}\n\n要求：{hint}",
            max_tokens=600,
            temperature=0.2,
        ).strip()
    except LLMError:
        return _fallback_answer(decision)


def _fallback_answer(decision: GroundingDecision) -> str:
    if decision.grounding == Grounding.INFERENCE:
        return "基于当前知识包中的材料可以作出推断，但这些材料不足以给出确定结论。"
    if decision.grounding == Grounding.EVIDENCE:
        # 有证据但生成不可用：这是服务问题，不是知识问题。
        # 不能说成"没有足够依据" —— 那会把 grounding=evidence 打成自相矛盾。
        return "当前知识包中有直接支持这个问题的证据，但答案生成服务暂不可用，无法组织成完整回答。"
    return "当前知识包没有足够依据回答这个问题。"


# ---------------- 判定与答案的一致性 ----------------

# 这些是"拒绝回答"的措辞。模型有时会诚实地承认材料不够，
# 此时 grounding 却仍是 evidence —— 前端就会显示"有依据"配一段"没依据"的话。
#
# 只能降级，不能升级：模型说无法回答 → 降成 unknown；
# 模型没这么说 → 保持程序判定，不因为文风像推断就改分类。
# 分类权威仍在 GroundingDecider，这里只是防两者互相矛盾。
_REFUSAL_MARKERS = ("没有足够依据", "无法回答", "无足够依据")

# 这些是"把话说成推断而不是事实"的措辞。
#
# 有保留措辞的答案，即使同时说了"依据不足"，仍然是在给推断 ——
# 真实出现过的例子：
#   「材料中只有一条待验证线索……但该说法存在争议，不能作为确定结论。
#     基于现有材料可以推测，伯努利原理与飞机升力有关」
# 这种答案判 unknown 会把已经给出的推断藏起来，反而不如 inference 诚实。
_INFERENCE_HEDGES = ("推测", "推断", "可能", "似乎", "或许", "大概")


def _guard_grounding_consistency(
    answer: str, decision: GroundingDecision
) -> GroundingDecision:
    """答案明说无法回答时，把 grounding 降到 unknown。

    两个条件同时成立才降：
      ① 出现拒答措辞
      ② 整段没有任何保留措辞（说明它不是在给推断，而是真的答不了）

    只有 ① 就降会误伤带保留措辞的推断 —— 那种答案说"材料不足"是
    诚实的限定，不是说"我答不了"。
    """
    if decision.grounding == Grounding.UNKNOWN:
        return decision
    if not any(marker in answer for marker in _REFUSAL_MARKERS):
        return decision
    if any(hedge in answer for hedge in _INFERENCE_HEDGES):
        return decision

    return GroundingDecision(
        grounding=Grounding.UNKNOWN,
        # 依据本身没问题，但答案没用上 —— 不再声称有依据
        allowed_evidence_ids=[],
        allowed_claim_ids=[],
        refuting_evidence_ids=decision.refuting_evidence_ids,
        background_evidence_ids=decision.background_evidence_ids,
        reason=(
            f"{decision.reason}；但组织出的答案明确表示无法回答，"
            "grounding 由 " + decision.grounding.value + " 降为 unknown"
        ),
    )


# ---------------- 主服务 ----------------

class QuestionAnswerService:
    """唯一答案生成与 grounding 判定入口。"""

    def __init__(self, retriever: PackageQuestionRetriever | None = None) -> None:
        self.retriever = retriever or PackageQuestionRetriever()
        self.tracer = QuestionTraceService()

    def ask(self, package_id: str, question: str, request_id: str = "") -> AskData:
        started = time.monotonic()
        pkg = get_package(package_id)

        if pkg is None:
            # 路由层会先校验，这里防御一次
            return AskData(
                answer="知识包不存在。",
                grounding=Grounding.UNKNOWN.value,
                request_id=request_id,
            )

        ctx = self.retriever.retrieve(pkg, question)
        decision = decide_grounding(ctx, pkg)     # 先判定
        answer = _compose_answer(question, decision, ctx, pkg)   # 后生成
        decision = _guard_grounding_consistency(answer, decision)  # 只降不升

        duration_ms = int((time.monotonic() - started) * 1000)
        self.tracer.record(AskTrace(
            request_id=request_id,
            package_id=package_id,
            question=question,
            grounding=decision.grounding,
            evidence_ids=decision.allowed_evidence_ids,
            claim_ids=decision.allowed_claim_ids,
            refuting_evidence_ids=decision.refuting_evidence_ids,
            background_evidence_ids=decision.background_evidence_ids,
            duration_ms=duration_ms,
            reason=decision.reason,
        ))

        return AskData(
            answer=answer,
            grounding=decision.grounding.value,
            evidence_ids=decision.allowed_evidence_ids,
            claim_ids=decision.allowed_claim_ids,
            request_id=request_id,
        )


# 单例，路由直接用
question_answer_service = QuestionAnswerService()
