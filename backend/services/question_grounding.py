"""追问的 grounding 判定。

## 为什么单独一个模块

`evidence / inference / unknown` 是 M3 的产品安全边界，不是模型自报的标签。

原则（顺序不能反）：

    先由代码决定「允许使用哪些依据」
    再让模型基于这些依据组织语言

如果反过来——模型先写答案再自己选标签——三分类就失去意义，
而且模型没有能力区分「材料支持我」和「材料只是相关」。

## 两条最容易踩的坑

1. 检索到了 Evidence，但它 refutes 答案
   → refutes 关系不进 allowed_evidence_ids，不能判 evidence
   → 反驳材料只写 Trace，绝不进响应 evidence_ids

2. Claim 本身 insufficient 或 disputed
   → 不能包装成确定事实，最多 inference

## 不做什么

· 不调模型
· 不查数据库
· 不做全网检索
· 不生成答案文本

这个模块只做一件事：看包内材料，给出确定性的分类和允许引用的 ID。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from models.claim import Claim, ClaimEvidence
from models.evidence import Evidence
from models.knowledge import Controversy, KnowledgePackage


class Grounding(str, Enum):
    """答案的知识依据类型。

    命名注意：用 evidence，不用 cached_evidence。
    cached 会被误读成「缓存命中」，但这里表达的是知识依据，
    缓存是技术实现，不该混进来源分类。
    """

    EVIDENCE = "evidence"
    INFERENCE = "inference"
    UNKNOWN = "unknown"


@dataclass
class RetrievedContext:
    """A 的包内检索能力返回的材料。

    ID 必须属于当前 package。C 侧仍会再校验一次，
    不信任上游，避免跨包引用。
    """

    claims: list[Claim] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    controversies: list[Controversy] = field(default_factory=list)


@dataclass
class GroundingDecision:
    """判定结果。

    allowed_* 是「模型被允许引用的 ID」，不是「检索到的所有 ID」。

    响应契约里 evidence_ids 的语义是「支持答案的证据」，所以：

        反驳材料 → refuting_evidence_ids，只写 Trace，绝不进 evidence_ids
        背景材料 → background_evidence_ids，只写 Trace，也不进 evidence_ids

    这两类留在判定结果里是为了可解释性：出问题时能看出
    「明明有材料，为什么判成 inference」。
    reason 同样只写 Trace，不返回前端。
    """

    grounding: Grounding
    allowed_evidence_ids: list[str] = field(default_factory=list)
    allowed_claim_ids: list[str] = field(default_factory=list)
    refuting_evidence_ids: list[str] = field(default_factory=list)
    background_evidence_ids: list[str] = field(default_factory=list)
    reason: str = ""


# 只有这些关系算「材料支持主张」
_SUPPORTING_RELATIONS = frozenset({"supports"})

# 这些关系明确反对主张，不能出现在 evidence_ids 里
_REFUTING_RELATIONS = frozenset({"refutes"})

# 这些状态不能作为确定事实
_WEAK_CLAIM_STATUSES = frozenset({"insufficient", "disputed"})

# 这些状态说明「知识包自己已经采信过这条主张」。
# 注意 Claim.evidence_status 默认就是 insufficient，所以这个判定是有意义的。
_STRONG_CLAIM_STATUSES = frozenset({"supported", "partially_supported"})

# 能单独支撑「推断」的关系。
# mentions 只是"提到了"，材料不说明任何立场，单靠它不足以构成推断依据，
# 只能作背景。
_INFERENCE_RELATIONS = frozenset({"supports", "refutes", "supplements"})


def decide_grounding(ctx: RetrievedContext, package: KnowledgePackage) -> GroundingDecision:
    """确定性判定 grounding。

    判定顺序固定：

        ① 找 supports + accepted 的 ClaimEvidence
        ② 对应 Claim 状态正常 → EVIDENCE
        ③ 否则有相关且被采信的 Claim → INFERENCE
        ④ 否则 → UNKNOWN

    整个过程不调模型、不查外部。同样的输入永远得到同样的输出。
    """
    # 建立包内白名单，防 A 返回包外 ID
    package_claims = {c.claim_id: c for c in package.claims}
    package_evidence_ids = {e.evidence_id for e in package.evidence}

    # 检索结果只用来提供 ID —— 对象一律从 package 白名单里重新取。
    #
    # 只校验 ID 归属是不够的：上游可以返回一个合法 ID 配一个被改过的对象
    # （故意或 bug），比如把 evidence_status 从 insufficient 改成 supported，
    # 判定就会误判成 evidence。判定依据必须来自知识包本身。
    ctx_claims: list[Claim] = []
    _seen_claims: set[str] = set()
    for c in ctx.claims:
        pkg_claim = package_claims.get(c.claim_id)
        if pkg_claim is None or c.claim_id in _seen_claims:
            continue
        _seen_claims.add(c.claim_id)
        ctx_claims.append(pkg_claim)

    ctx_evidence_ids = {e.evidence_id for e in ctx.evidence if e.evidence_id in package_evidence_ids}

    if not ctx_claims and not ctx_evidence_ids:
        return GroundingDecision(
            grounding=Grounding.UNKNOWN,
            reason="包内没有检索到相关材料",
        )

    # 关系表以包里的为准，不用 ctx 自带的关系 —— 真相在 package.claim_evidences
    ctx_claim_ids = {c.claim_id for c in ctx_claims}
    supporting_links: list[ClaimEvidence] = []
    refuting_links: list[ClaimEvidence] = []
    background_links: list[ClaimEvidence] = []

    for link in package.claim_evidences:
        if link.claim_id not in ctx_claim_ids:
            continue
        if link.evidence_id not in ctx_evidence_ids:
            continue
        if link.review_status != "accepted":
            # 模型说了但还没采信 —— 不能当依据
            continue
        if link.relation in _SUPPORTING_RELATIONS:
            supporting_links.append(link)
        elif link.relation in _REFUTING_RELATIONS:
            refuting_links.append(link)
        else:
            # supplements / mentions：相关但不是支持，只能作背景
            background_links.append(link)

    refuting_ids = _dedup([link.evidence_id for link in refuting_links])
    background_ids = _dedup([link.evidence_id for link in background_links])

    # ① 有直接支持性证据，且对应 Claim 状态不是 insufficient / disputed
    claim_by_id = {c.claim_id: c for c in ctx_claims}
    strong_evidence_ids: list[str] = []
    for link in supporting_links:
        claim = claim_by_id.get(link.claim_id)
        if claim is None:
            continue
        if claim.evidence_status in _WEAK_CLAIM_STATUSES:
            continue
        strong_evidence_ids.append(link.evidence_id)

    if strong_evidence_ids:
        return GroundingDecision(
            grounding=Grounding.EVIDENCE,
            allowed_evidence_ids=_dedup(strong_evidence_ids),
            allowed_claim_ids=_dedup([link.claim_id for link in supporting_links
                                      if link.evidence_id in strong_evidence_ids]),
            # 有反驳材料也记下来：答案有依据，但材料存在分歧，前端和排查都该知道
            refuting_evidence_ids=refuting_ids,
            background_evidence_ids=background_ids,
            reason="存在被采信的 supports 关系，且对应 Claim 状态正常"
                   + (f"；另有反驳材料 {','.join(refuting_ids)}，未计入 evidence_ids"
                      if refuting_ids else ""),
        )

    # ② 推断的依据必须实打实存在，不能「检索到 Claim 就算有依据」
    #
    # 两种才算：
    #   ① 至少一条被采信的 supports / refutes / supplements 关系
    #      （mentions 只是"提到了"，单靠它不构成推断依据）
    #   ② Claim 自身状态已经是 supported / partially_supported
    #      —— 说明知识包在生成阶段已经采信过这条主张，
    #         即使这次没检索到它的证据，主张本身仍是包内已核对的内容
    has_inference_material = any(
        link.relation in _INFERENCE_RELATIONS
        for link in (*supporting_links, *refuting_links, *background_links)
    )
    strong_status_claims = [
        c for c in ctx_claims if c.evidence_status in _STRONG_CLAIM_STATUSES
    ]

    if has_inference_material or strong_status_claims:
        # 写清「哪条 Claim 是什么状态」，Trace 才能解释为什么不是 evidence
        weak_claims = [
            f"{c.claim_id}({c.evidence_status})" for c in ctx_claims
            if c.evidence_status in _WEAK_CLAIM_STATUSES
        ]
        notes: list[str] = ["没有可用的直接支持证据"]
        if weak_claims:
            notes.append(f"弱状态 Claim: {','.join(weak_claims)}")
        if refuting_ids:
            notes.append(f"存在反驳材料 {','.join(refuting_ids)}，不作为答案依据")
        if background_ids:
            notes.append(f"背景材料 {','.join(background_ids)} 仅相关，不构成支持")
        if not has_inference_material:
            notes.append("推断依据来自 Claim 自身已采信的状态")

        return GroundingDecision(
            grounding=Grounding.INFERENCE,
            allowed_claim_ids=_dedup([c.claim_id for c in ctx_claims]),
            # 推断没有「支持答案的证据」，evidence_ids 必须为空 ——
            # 否则前端会把 refutes 材料当成支持依据展示
            allowed_evidence_ids=[],
            refuting_evidence_ids=refuting_ids,
            background_evidence_ids=background_ids,
            reason="；".join(notes) + "；按推断处理，evidence_ids 置空",
        )

    # ③ 只有未采信的关系、或只有弱状态 Claim
    #
    # 检索到了东西，但没有任何一条能当依据：关系全 pending，
    # 或只有 mentions，或 Claim 自己就是 insufficient / disputed。
    # 这时必须诚实说不知道 —— 把未核对的材料包装成推断，
    # 等于用"推断"的措辞掩盖"没有依据"。
    if ctx_claims or refuting_ids or background_ids or ctx_evidence_ids:
        pending_only = not has_inference_material and not strong_status_claims
        return GroundingDecision(
            grounding=Grounding.UNKNOWN,
            refuting_evidence_ids=refuting_ids,
            background_evidence_ids=background_ids,
            reason=(
                "检索到材料，但没有任何一条构成可用的推断依据"
                f"（Claim {len(ctx_claims)} 条，"
                f"状态: {','.join(f'{c.claim_id}({c.evidence_status})' for c in ctx_claims) or '无'}；"
                + ("关系均未采信；" if pending_only else "")
                + "按 unknown 处理"
            ),
        )

    return GroundingDecision(
        grounding=Grounding.UNKNOWN,
        reason="包内材料不足以判定依据",
    )


def _dedup(items: list[str]) -> list[str]:
    """保序去重。ID 顺序稳定，便于 Trace 对比。"""
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out
