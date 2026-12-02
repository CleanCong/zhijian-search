"""编排层：候选召回 → 模型判断 → 校验 → ClaimEvidence。

三件事必须在这里做对：

1. **校验模型输出**。ID 不存在、relation 非法、confidence 越界，一律拦掉，
   不让脏值流进知识包。
2. **置信度门槛**。高置信才采纳；中等的保留但标待复核；低的降级为 mentions。
   低置信的 refutes 绝不能直接把 Claim 标成争议。
3. **失败不伪装**。模型调用失败的那些对，留 pending 并记录原因，
   不要写成 mentions——"没判断"和"判断为仅提及"是两回事。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from models import Claim, ClaimEvidence, Evidence
from models.claim import RELATION_LABELS, Relation
from evidence.candidate_retriever import Candidate, retrieve_candidates
from evidence.relation_classifier import classify_relations

# 采纳门槛。这两个数是工程起始值，需要用人工标注样本校准，
# 不能当成模型置信度已经过统计校准。
ACCEPT_THRESHOLD = 0.80
REVIEW_THRESHOLD = 0.60

# 关系判断的预算：每批 12 对，最多 3 批 = 36 对
# 与 CONSTRAINTS 第 2.2 节一致。超出部分标 pending，不能假装分析过。
BATCH_SIZE = 12
MAX_BATCHES = 3
MAX_PAIRS = BATCH_SIZE * MAX_BATCHES

# 每条 Claim 优先获得的基础配额（Q1-a 的公平性要求）
#
# 为什么不能按全局分数取前 36 对：
#   实测 22 条 Claim、176 对候选，按分数排序取 36 对，
#   结果 14 条 Claim 被判 partially_supported —— 不是证据不足，
#   是它们的候选分数低，一条都没轮到分析。
#   而分数低往往意味着"表述不典型"，恰恰可能是最有价值的新观点。
#
# 先给每条 2 个候选（覆盖），剩下的按分数分配（深度）。
BASE_QUOTA_PER_CLAIM = 2

VALID_RELATIONS = set(RELATION_LABELS.keys())
MAX_DEEP_ANALYSIS_CLAIMS = 12


def _select_claims_for_deep_analysis(
    claims: list[Claim],
    by_claim: dict[str, list[Candidate]],
) -> tuple[list[Claim], list[str]]:
    """按主题/类型轮流选 12 条，避免简单按分数只取热门观点。"""
    if len(claims) <= MAX_DEEP_ANALYSIS_CLAIMS:
        return claims, []

    groups: dict[str, list[Claim]] = {}
    for claim in claims:
        theme = claim.topic or claim.claim_type or "未分类"
        groups.setdefault(theme, []).append(claim)

    selected: list[Claim] = []
    while len(selected) < MAX_DEEP_ANALYSIS_CLAIMS:
        progressed = False
        for theme in list(groups):
            items = groups[theme]
            if not items:
                continue
            selected.append(items.pop(0))
            progressed = True
            if len(selected) >= MAX_DEEP_ANALYSIS_CLAIMS:
                break
        if not progressed:
            break

    selected_ids = {c.claim_id for c in selected}
    unselected = [c.claim_id for c in claims if c.claim_id not in selected_ids]
    return selected, unselected


@dataclass
class MatchReport:
    """匹配过程的体检报告，进 Trace。"""

    claim_count: int = 0
    evidence_count: int = 0
    candidate_count: int = 0
    judged_count: int = 0
    accepted: int = 0
    needs_review: int = 0
    rejected: int = 0
    pending: int = 0
    relation_counts: dict[str, int] = field(default_factory=dict)

    # 每条 Claim 的分析情况。用于回答「为什么这条没证据」：
    # analyzed=0 说明预算没轮到它，不是材料里没有。
    per_claim_analyzed: dict[str, int] = field(default_factory=dict)
    per_claim_deferred: dict[str, int] = field(default_factory=dict)
    claims_without_analysis: list[str] = field(default_factory=list)

    # 未入选本轮深度分析的 Claim（A 的 Claim 数量控制产生，C 只透传）
    #
    # 字段名统一为 not_selected_*，不用 unselected_*：
    #   「not selected」表达的是"这轮没选它"，不是"它被淘汰了"。
    # reasons 必须有 —— 只给 ID 的话，Trace 答不出"为什么这条没分析"。
    not_selected_claim_ids: list[str] = field(default_factory=list)
    not_selected_reasons: dict[str, str] = field(default_factory=dict)

    # 预算截断情况：候选总对数、实际分析、因预算跳过
    candidate_pairs_total: int = 0
    candidate_pairs_analyzed: int = 0
    candidate_pairs_deferred: int = 0
    budget_truncated: bool = False
    unselected_claim_ids: list[str] = field(default_factory=list)
    candidate_allocations: dict[str, str] = field(default_factory=dict)

    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "claims": self.claim_count,
            "evidences": self.evidence_count,
            "candidates": self.candidate_count,
            "judged": self.judged_count,
            "accepted": self.accepted,
            "needs_review": self.needs_review,
            "rejected": self.rejected,
            "pending": self.pending,
            "relations": self.relation_counts,
            "candidate_pairs_total": self.candidate_pairs_total,
            "per_claim_analyzed": self.per_claim_analyzed,
            "per_claim_deferred": self.per_claim_deferred,
            "claims_without_analysis": self.claims_without_analysis,
            "not_selected_claim_ids": self.not_selected_claim_ids,
            "not_selected_reasons": self.not_selected_reasons,
            "candidate_pairs_analyzed": self.candidate_pairs_analyzed,
            "candidate_pairs_deferred": self.candidate_pairs_deferred,
            "budget_truncated": self.budget_truncated,
            "errors": self.errors,
            "unselected_claim_ids": self.unselected_claim_ids,
            "candidate_allocations": self.candidate_allocations,
        }


def _decide_status(relation: str, confidence: float) -> tuple[str, str | None]:
    """按置信度决定采信状态。返回 (review_status, 降级后的 relation 或 None)。"""
    if confidence >= ACCEPT_THRESHOLD:
        return "accepted", None
    if confidence >= REVIEW_THRESHOLD:
        return "needs_review", None
    # 低置信一律降级为 mentions：不足以支撑任何明确的关系判断
    return "needs_review", "mentions"


def match_evidence(
    claims: list[Claim],
    evidences: list[Evidence],
    top_n: int = 8,
    max_pairs: int = MAX_PAIRS,
    allow_llm: bool = True,
) -> tuple[list[ClaimEvidence], MatchReport]:
    """为一组 Claim 建立与 Evidence 的关系。

    Args:
        allow_llm: False 时只做候选召回，全部关系留 pending，
                   用于离线测试与故障降级。
    """
    report = MatchReport(claim_count=len(claims), evidence_count=len(evidences))

    candidates = retrieve_candidates(claims, evidences, top_n=top_n)
    report.candidate_count = len(candidates)
    report.candidate_pairs_total = len(candidates)
    if not candidates:
        return [], report

    # 预算分配：先保证覆盖，再按分数分配剩余
    #
    # 如果按全局分数取前 N 对，低分 Claim 会一条都分不到（Q1-a）。
    # 改成两轮：
    #   第一轮 每条 Claim 先拿 base 个候选（覆盖）
    #   第二轮 剩余预算按分数分配（深度）
    deferred = []
    if len(candidates) > max_pairs:
        by_claim: dict[str, list] = {}
        for c in candidates:
            by_claim.setdefault(c.claim_id, []).append(c)
        for items in by_claim.values():
            items.sort(key=lambda x: x.score, reverse=True)

        claim_objects = [c for c in claims if c.claim_id in by_claim]
        deep_claims, unselected_ids = _select_claims_for_deep_analysis(
            claim_objects,
            by_claim,
        )
        report.unselected_claim_ids = unselected_ids

        deep_ids = {c.claim_id for c in deep_claims}
        for items in list(by_claim.values()):
            cid = items[0].claim_id if items else ""
            if cid not in deep_ids:
                deferred.extend(items)
                by_claim.pop(cid, None)

        # 第一轮：入选 Claim 各拿基础配额；基础配额不得因候选分数垄断。
        base = min(BASE_QUOTA_PER_CLAIM, max_pairs // max(len(by_claim), 1))
        selected = []
        base_keys: dict[str, set[str]] = {}
        for cid, items in by_claim.items():
            first = items[:base]
            selected.extend(first)
            del items[:base]
            base_keys[cid] = {
                ev.independence_key
                for ev in evidences
                if ev.evidence_id in {x.evidence_id for x in first}
                and ev.independence_key
            }

        remaining = max_pairs - len(selected)
        rest = [c for items in by_claim.values() for c in items]

        # 第二轮优先级：
        # 1. 不同 independence_key，补独立来源
        # 2. 当前候选覆盖较少的低覆盖 Claim
        # 3. 最后才按候选分数
        coverage_count = {cid: len(items) for cid, items in by_claim.items()}
        evidence_by_id = {ev.evidence_id: ev for ev in evidences}

        def allocation_key(candidate: Candidate) -> tuple:
            ev = evidence_by_id.get(candidate.evidence_id)
            key = ev.independence_key if ev else ""
            independent = 0 if key and key not in base_keys.get(candidate.claim_id, set()) else 1
            low_coverage = coverage_count.get(candidate.claim_id, 0)
            return independent, low_coverage, -candidate.score

        rest.sort(key=allocation_key)
        second = rest[:max(remaining, 0)]
        selected.extend(second)
        delayed = rest[max(remaining, 0):]
        deferred.extend(delayed)

        for candidate in second:
            ev = evidence_by_id.get(candidate.evidence_id)
            key = ev.independence_key if ev else ""
            independent = key not in base_keys.get(candidate.claim_id, set())
            reason = "补充独立来源" if independent else "补充低覆盖或候选方向"
            report.candidate_allocations[candidate.evidence_id] = (
                f"{candidate.claim_id}: {reason}; 候选分数 {candidate.score:.2f}"
            )

        candidates = selected
        report.candidate_pairs_deferred = len(deferred)
        report.budget_truncated = True
        report.errors.append(
            f"候选 {report.candidate_pairs_total} 对超过预算 {max_pairs} 对："
            f"每条 Claim 先分 {base} 个保证覆盖，剩余按分数分配，"
            f"{len(deferred)} 对标为待分析"
        )

    by_claim = {c.claim_id: c for c in claims}
    by_evidence = {e.evidence_id: e for e in evidences}

    relations: list[ClaimEvidence] = []

    if not allow_llm:
        for cand in candidates:
            relations.append(ClaimEvidence(
                claim_id=cand.claim_id, evidence_id=cand.evidence_id,
                relation="mentions", confidence=None,
                rationale="未启用模型判断", review_status="pending",
            ))
        for cand in deferred:
            relations.append(ClaimEvidence(
                claim_id=cand.claim_id, evidence_id=cand.evidence_id,
                relation="mentions", confidence=None,
                rationale=f"未分析：候选对数超出预算（评分 {cand.score:.2f}）",
                review_status="pending",
            ))
        # 没启用模型 = 一条都没真判，全部标未分析。
        # 不填的话 per_claim_analyzed 会是空 dict，
        # 下游无法区分「没轮到」和「判了但没证据」。
        for c in claims:
            report.per_claim_analyzed[c.claim_id] = 0
            skipped = sum(1 for d in deferred if d.claim_id == c.claim_id)
            if skipped:
                report.per_claim_deferred[c.claim_id] = skipped
            report.claims_without_analysis.append(c.claim_id)
        report.pending = len(relations)
        return relations, report

    pairs = [(by_claim[c.claim_id], by_evidence[c.evidence_id])
             for c in candidates
             if c.claim_id in by_claim and c.evidence_id in by_evidence]

    judged, errors = classify_relations(pairs)
    report.errors.extend(errors)
    report.candidate_pairs_analyzed = len(pairs)

    # 按 Claim 统计分析与跳过数（Q1-b 的可追溯性）
    for c in claims:
        analyzed = sum(1 for p in pairs if p[0].claim_id == c.claim_id)
        skipped = sum(1 for d in deferred if d.claim_id == c.claim_id)
        report.per_claim_analyzed[c.claim_id] = analyzed
        if skipped:
            report.per_claim_deferred[c.claim_id] = skipped
        if analyzed == 0:
            report.claims_without_analysis.append(c.claim_id)

    seen: set[tuple[str, str]] = set()

    for item in judged:
        cid, eid = item["claim_id"], item["evidence_id"]
        if cid not in by_claim or eid not in by_evidence:
            report.errors.append(f"模型返回了不存在的引用：{cid}/{eid}")
            continue
        relation = item["relation"]
        if relation not in VALID_RELATIONS:
            report.errors.append(f"非法 relation「{relation}」（{cid}/{eid}），已跳过")
            continue
        conf = item["confidence"]
        if not isinstance(conf, (int, float)) or not 0.0 <= conf <= 1.0:
            report.errors.append(f"confidence 越界（{cid}/{eid}），已跳过")
            continue

        status, downgraded = _decide_status(relation, conf)
        final_relation: Relation = (downgraded or relation)  # type: ignore[assignment]
        rationale = item.get("rationale") or ""
        if downgraded:
            rationale = f"{rationale}（置信度 {conf:.2f} 不足，降级为仅提及）".strip()

        relations.append(ClaimEvidence(
            claim_id=cid,
            evidence_id=eid,
            relation=final_relation,
            confidence=conf,
            rationale=rationale,
            evidence_quote=item.get("evidence_quote"),
            review_status=status,  # type: ignore[arg-type]
        ))
        seen.add((cid, eid))
        report.judged_count += 1

    # 模型没覆盖到的候选，留 pending（通常是批次失败）
    for cand in candidates:
        key = (cand.claim_id, cand.evidence_id)
        if key in seen:
            continue
        if any(f"{cand.claim_id}/{cand.evidence_id}" in e for e in report.errors):
            continue
        relations.append(ClaimEvidence(
            claim_id=cand.claim_id, evidence_id=cand.evidence_id,
            relation="mentions", confidence=None,
            rationale="模型未返回该对的判断", review_status="pending",
        ))

    # 预算没处理到的候选，标 pending 并注明原因 —— 不能静默丢弃
    for cand in deferred:
        relations.append(ClaimEvidence(
            claim_id=cand.claim_id, evidence_id=cand.evidence_id,
            relation="mentions", confidence=None,
            rationale=f"未分析：候选对数超出预算（评分 {cand.score:.2f}）",
            review_status="pending",
        ))

    # 同源内部冲突：同一 independence_key 下同时出现 supports 与 refutes
    by_evidence_key: dict[str, set[str]] = {}
    for r in relations:
        if r.review_status != "accepted":
            continue
        ev = by_evidence.get(r.evidence_id)
        if ev is None:
            continue
        by_evidence_key.setdefault(f"{r.claim_id}|{ev.independence_key}", set()).add(r.relation)

    conflicted = {
        (k.split("|", 1)[0], k.split("|", 1)[1])
        for k, rels in by_evidence_key.items()
        if "supports" in rels and "refutes" in rels
    }
    if conflicted:
        report.errors.append(f"检测到 {len(conflicted)} 个来源内部同时存在支持与反驳，已标记待复核")

    # 统计。
    # relation_counts 只统计「模型真实判断过」的关系。
    # pending 记录的 relation 是占位的 "mentions"，如果一起算，
    # 统计会显示"58 条仅提及"，而实际模型只判了 6 条 —— 数字骗人。
    for r in relations:
        if r.review_status != "pending":
            report.relation_counts[r.relation] = report.relation_counts.get(r.relation, 0) + 1
        if r.review_status == "accepted":
            report.accepted += 1
        elif r.review_status == "needs_review":
            report.needs_review += 1
        elif r.review_status == "rejected":
            report.rejected += 1
        else:
            report.pending += 1

    return relations, report
