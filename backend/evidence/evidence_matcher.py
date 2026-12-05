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


def _direction_hint(text: str) -> str:
    """Return a cautious lexical cue, not a predicted relation label."""
    lowered = (text or "").lower()
    if any(cue in lowered for cue in (
        "不支持", "不成立", "不能", "无法", "并非", "不一定", "未必", "缺乏",
        "相反", "不适合", "并不", "而非", "不是", "否定", "错误", "局限",
        "不足", "无关", "cannot", "never", "not ", "no ",
    )):
        return "counterevidence_wording"
    if any(cue in lowered for cue in (
        "能够", "可以", "有助于", "导致", "产生", "来源", "支持", "确认", "证明",
        "明确", "确实", "提升", "改善", "适合", "contribute", "supports", "causes",
    )):
        return "affirmative_wording"
    return "unknown_wording"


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
    not_selected_claim_ids: list[str] = field(default_factory=list)
    not_selected_reasons: dict[str, str] = field(default_factory=dict)
    # 候选级分配原因。key 格式：`claim_id::evidence_id`
    #
    # 用 "::" 而不是 "|"：契约里定的是前者，而且 "|" 在 markdown 表格里
    # 会被当分隔符，粘到文档里就断列了。
    # 候选级分配原因。key 格式：`claim_id::evidence_id`
    #
    # 用 "::" 而不是 "|"：契约里定的是前者，而且 "|" 在 markdown 表格里
    # 会被当分隔符，粘到文档里就断列了。
    candidate_allocations: dict[str, str] = field(default_factory=dict)

    errors: list[str] = field(default_factory=list)

    @property
    def unselected_claim_ids(self) -> list[str]:
        """Backward-compatible alias for existing in-process callers."""
        return self.not_selected_claim_ids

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


def _flush_candidate_ledger(
    ledger,
    all_candidates: list[Candidate],
    analyzed_keys: set[tuple[str, str]],
    seen_keys: set[tuple[str, str]],
    relations: list[ClaimEvidence],
    report: MatchReport,
) -> None:
    """把「哪些候选真的被判了、哪些没轮到」回填给追踪器。

    不能靠 relations 反推：被预算跳过的候选也会写成
    mentions/pending 的 ClaimEvidence（见本函数调用方的两处补齐逻辑），
    光看 relations 会把「没分析」误记成「分析后无关」。
    所以判定只认两个集合：真正送进分析的 analyzed_keys、模型有效返回的 seen_keys。
    """
    if ledger is None:
        return
    rel_by_key = {(r.claim_id, r.evidence_id): r for r in relations}
    deferred_claims = set(report.not_selected_claim_ids)

    for cand in all_candidates:
        key = (cand.claim_id, cand.evidence_id)
        if key in seen_keys and key in rel_by_key:
            rel = rel_by_key[key]
            ledger.record_analyzed(
                cand.claim_id, cand.evidence_id,
                relation=rel.relation,
                review_status=rel.review_status,
                score=cand.score,
            )
        elif key in analyzed_keys:
            # 送进去了但模型没给出可用的判断
            ledger.record_not_analyzed(
                cand.claim_id, cand.evidence_id,
                reason="llm_missing", score=cand.score,
            )
        else:
            reason = "claim_cap" if cand.claim_id in deferred_claims else "budget"
            ledger.record_not_analyzed(
                cand.claim_id, cand.evidence_id,
                reason=reason, score=cand.score,
            )


def match_evidence(
    claims: list[Claim],
    evidences: list[Evidence],
    top_n: int = 8,
    max_pairs: int = MAX_PAIRS,
    allow_llm: bool = True,
    ledger=None,
) -> tuple[list[ClaimEvidence], MatchReport]:
    """为一组 Claim 建立与 Evidence 的关系。

    Args:
        allow_llm: False 时只做候选召回，全部关系留 pending，
                   用于离线测试与故障降级。
        ledger: 可选的候选追踪记录器，记录每条候选是分析了、被预算跳过，
                还是模型没返回。不传时行为与之前一致。
    """
    report = MatchReport(claim_count=len(claims), evidence_count=len(evidences))

    candidates = retrieve_candidates(claims, evidences, top_n=top_n, ledger=ledger)
    # 候选全集的快照。下面会把 candidates 覆盖成「实际进入分析的子集」，
    # 回填追踪时需要知道原本有哪些候选被丢了。
    all_candidates = list(candidates)
    report.candidate_count = len(candidates)
    report.candidate_pairs_total = len(candidates)
    effective_max_pairs = min(MAX_PAIRS, max(0, max_pairs))
    by_claim: dict[str, list[Candidate]] = {}
    for candidate in candidates:
        by_claim.setdefault(candidate.claim_id, []).append(candidate)
    for items in by_claim.values():
        items.sort(key=lambda item: item.score, reverse=True)

    claim_objects = [claim for claim in claims if claim.claim_id in by_claim]
    deep_claims, _ = _select_claims_for_deep_analysis(
        claim_objects, by_claim
    )
    deep_ids = {claim.claim_id for claim in deep_claims}
    for claim in claims:
        if claim.claim_id not in deep_ids:
            if claim.claim_id in by_claim:
                # 有候选，但没被 12 条上限选中 —— 这是「主动未入选」
                report.not_selected_claim_ids.append(claim.claim_id)
                report.not_selected_reasons[claim.claim_id] = (
                    "Claim 选择上限为 12，按主题/类型轮转后未入选"
                )
            else:
                # 压根没召回候选 —— 这是「尚未分析」，不是主动排除。
                # 两者混进同一字段，前端会把它显示成「未纳入本轮」，
                # 用户以为是系统主动选择的，实际是压根没找到材料。
                report.claims_without_analysis.append(claim.claim_id)
                report.not_selected_reasons[claim.claim_id] = "没有召回候选材料"

    deferred: list[Candidate] = [
        candidate
        for cid, items in by_claim.items()
        if cid not in deep_ids
        for candidate in items
    ]
    active_by_claim = {
        cid: items for cid, items in by_claim.items() if cid in deep_ids
    }
    claim_by_id = {claim.claim_id: claim for claim in claims}
    evidence_by_id = {ev.evidence_id: ev for ev in evidences}
    selected: list[Candidate] = []
    second_round: list[Candidate] = []
    first_round: list[Candidate] = []
    first_judged: list[dict] = []
    first_errors: list[str] = []
    second_round_reasons: dict[tuple[str, str], str] = {}
    base_keys: dict[str, set[str]] = {}
    selected_directions: dict[str, set[str]] = {}

    if len(candidates) - len(deferred) > effective_max_pairs:
        base = min(
            BASE_QUOTA_PER_CLAIM,
            effective_max_pairs // max(len(active_by_claim), 1),
        )
        for cid, items in active_by_claim.items():
            first = items[:base]
            selected.extend(first)
            first_round.extend(first)
            del items[:base]
            base_keys[cid] = set()
            selected_directions[cid] = set()
            for candidate in first:
                evidence = evidence_by_id.get(candidate.evidence_id)
                if evidence and evidence.independence_key:
                    base_keys[cid].add(evidence.independence_key)
                hint = _direction_hint(evidence.content if evidence else "")
                direction_note = {
                    "counterevidence_wording": "可能涉及反向论据措辞",
                    "affirmative_wording": "可能涉及支持性措辞",
                    "unknown_wording": "未识别方向措辞",
                }[hint]
                report.candidate_allocations[
                    f"{candidate.claim_id}::{candidate.evidence_id}"
                ] = (
                    f"首轮基础覆盖；{direction_note}，候选关系待判"
                    f"（分数 {candidate.score:.2f}）"
                )

        if allow_llm and first_round:
            first_pairs = [
                (claim_by_id[cand.claim_id], evidence_by_id[cand.evidence_id])
                for cand in first_round
                if cand.claim_id in claim_by_id and cand.evidence_id in evidence_by_id
            ]
            first_judged, first_errors = classify_relations(first_pairs)
            for item in first_judged:
                relation = item.get("relation")
                confidence = item.get("confidence")
                cid = item.get("claim_id")
                if (
                    relation in ("supports", "refutes")
                    and cid in selected_directions
                    and isinstance(confidence, (int, float))
                    and 0.0 <= confidence <= 1.0
                ):
                    status, _ = _decide_status(relation, confidence)
                    if status == "accepted":
                        selected_directions[cid].add(relation)

        # M1 总计最多三批。第一轮反馈越少，第二轮可用批次数越多。
        first_batches = (len(first_round) + BATCH_SIZE - 1) // BATCH_SIZE
        remaining_batches = max(0, MAX_BATCHES - first_batches)
        remaining = min(
            remaining_batches * BATCH_SIZE,
            max(0, effective_max_pairs - len(selected)),
        )
        rest = [candidate for items in active_by_claim.values() for candidate in items]
        coverage_count = {
            cid: sum(1 for candidate in selected if candidate.claim_id == cid)
            for cid in active_by_claim
        }

        def allocation_key(candidate: Candidate) -> tuple:
            evidence = evidence_by_id.get(candidate.evidence_id)
            hint = _direction_hint(evidence.content if evidence else "")
            target_direction = {
                "counterevidence_wording": "refutes",
                "affirmative_wording": "supports",
            }.get(hint)
            direction_gap = 0 if (
                target_direction
                and target_direction not in selected_directions.get(candidate.claim_id, set())
            ) else 1
            independence_key = evidence.independence_key if evidence else ""
            independent = (
                0 if independence_key
                and independence_key not in base_keys.get(candidate.claim_id, set())
                else 1
            )
            return (
                direction_gap,
                independent,
                coverage_count.get(candidate.claim_id, 0),
                -candidate.score,
            )

        while rest and len(second_round) < remaining:
            rest.sort(key=allocation_key)
            candidate = rest.pop(0)
            second_round.append(candidate)
            evidence = evidence_by_id.get(candidate.evidence_id)
            hint = _direction_hint(evidence.content if evidence else "")
            target_direction = {
                "counterevidence_wording": "refutes",
                "affirmative_wording": "supports",
            }.get(hint)
            direction_gap = bool(
                target_direction
                and target_direction not in selected_directions.get(candidate.claim_id, set())
            )
            independence_key = evidence.independence_key if evidence else ""
            independent = bool(
                independence_key
                and independence_key not in base_keys.get(candidate.claim_id, set())
            )
            if direction_gap:
                reason = "补充尚未覆盖的方向（候选材料待判，非预判关系）"
            elif independent:
                reason = "补充独立来源"
            else:
                reason = "补充低覆盖 Claim"
            second_round_reasons[
                (candidate.claim_id, candidate.evidence_id)
            ] = reason
            if independence_key:
                base_keys.setdefault(candidate.claim_id, set()).add(independence_key)
            coverage_count[candidate.claim_id] = (
                coverage_count.get(candidate.claim_id, 0) + 1
            )
        selected.extend(second_round)
        deferred.extend(rest)

    else:
        selected = [
            candidate
            for cid, items in active_by_claim.items()
            for candidate in items
        ]
        for cid in active_by_claim:
            selected_directions[cid] = set()
            base_keys[cid] = set()
        for candidate in selected:
            evidence = evidence_by_id.get(candidate.evidence_id)
            if evidence and evidence.independence_key:
                base_keys[candidate.claim_id].add(evidence.independence_key)

    second_keys = {
        (candidate.claim_id, candidate.evidence_id) for candidate in second_round
    }
    for candidate in selected:
        allocation_key = f"{candidate.claim_id}::{candidate.evidence_id}"
        if allocation_key in report.candidate_allocations:
            continue
        if (candidate.claim_id, candidate.evidence_id) in second_keys:
            reason = second_round_reasons[
                (candidate.claim_id, candidate.evidence_id)
            ]
            report.candidate_allocations[allocation_key] = (
                f"{reason}；候选分数 {candidate.score:.2f}"
            )
        else:
            evidence = evidence_by_id.get(candidate.evidence_id)
            hint = _direction_hint(evidence.content if evidence else "")
            direction_note = {
                "counterevidence_wording": "可能涉及反向论据措辞",
                "affirmative_wording": "可能涉及支持性措辞",
                "unknown_wording": "未识别方向措辞",
            }[hint]
            report.candidate_allocations[allocation_key] = (
                f"预算内候选均入选；{direction_note}，候选关系待判"
                f"（分数 {candidate.score:.2f}）"
            )

    for candidate in deferred:
        cid_eid = f"{candidate.claim_id}::{candidate.evidence_id}"
        if candidate.claim_id not in deep_ids:
            reason = "所属 Claim 未入选（Claim 上限 12）"
        else:
            evidence = evidence_by_id.get(candidate.evidence_id)
            hint = _direction_hint(evidence.content if evidence else "")
            # hint 是措辞类型（counterevidence_wording / affirmative_wording），
            # selected_directions 存的是关系（supports / refutes）。
            # 直接比较永远不等，会把「已覆盖」误判成「未覆盖」。
            target_direction = {
                "counterevidence_wording": "refutes",
                "affirmative_wording": "supports",
            }.get(hint)
            if (
                target_direction
                and target_direction not in selected_directions.get(candidate.claim_id, set())
            ):
                reason = "候选可补充尚未覆盖的方向，但预算已用尽"
            else:
                reason = "候选因关系分析预算已用尽而递延"
        report.candidate_allocations[cid_eid] = (
            f"未入选：{reason}；候选分数 {candidate.score:.2f}"
        )

    report.candidate_pairs_deferred = len(deferred)
    report.budget_truncated = bool(deferred)
    candidates = selected
    if deferred:
        report.errors.append(
            f"候选 {report.candidate_pairs_total} 对，分析上限为 "
            f"{effective_max_pairs} 对且每次最多分析 12 条 Claim；"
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
            # 未入选的 Claim 已经在 not_selected_claim_ids 里，
            # 不能再进 claims_without_analysis —— 两个字段语义不同：
            #   未入选 = 有候选但被 12 条上限排除（主动选择）
            #   尚未分析 = 压根没候选，或入选了一条都没轮到（被动结果）
            if c.claim_id not in report.not_selected_claim_ids:
                report.claims_without_analysis.append(c.claim_id)
        report.pending = len(relations)
        # 未启用模型：一条都没真判，全部记「未分析」
        _flush_candidate_ledger(ledger, all_candidates, set(), set(), relations, report)
        return relations, report

    pairs = [(by_claim[c.claim_id], by_evidence[c.evidence_id])
             for c in candidates
             if c.claim_id in by_claim and c.evidence_id in by_evidence]
    first_keys = {
        (candidate.claim_id, candidate.evidence_id)
        for candidate in first_round
    }
    remaining_pairs = [
        pair for pair in pairs
        if (pair[0].claim_id, pair[1].evidence_id) not in first_keys
    ]
    later_judged, later_errors = classify_relations(remaining_pairs)
    judged = first_judged + later_judged
    errors = first_errors + later_errors
    report.errors.extend(errors)
    report.candidate_pairs_analyzed = len(pairs)

    # 按 Claim 统计分析与跳过数（Q1-b 的可追溯性）
    for c in claims:
        analyzed = sum(1 for p in pairs if p[0].claim_id == c.claim_id)
        skipped = sum(1 for d in deferred if d.claim_id == c.claim_id)
        report.per_claim_analyzed[c.claim_id] = analyzed
        if skipped:
            report.per_claim_deferred[c.claim_id] = skipped
        if analyzed == 0 and c.claim_id not in report.not_selected_claim_ids:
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
        report.errors.append(
            f"检测到 {len(conflicted)} 个来源内部同时存在支持与反驳；"
            "该来源不会计入有效支持数或反驳数"
        )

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

    analyzed_keys = {(pair[0].claim_id, pair[1].evidence_id) for pair in pairs}
    _flush_candidate_ledger(ledger, all_candidates, analyzed_keys, seen, relations, report)
    return relations, report
