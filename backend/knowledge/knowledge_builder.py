"""KnowledgePackage 构建入口。

## 这是 A 交给 B 的唯一入口

```python
pkg = build_knowledge_package(evidences, query)
```

内部串联四步，顺序不能反：

    extract  →  merge  →  match  →  enrich  →  finalize

反了会出问题：先 match 再 merge，ClaimEvidence 会指向被删掉的 claim_id。

## M1 的边界

争议、共识、未解问题用**规则推导**（从 Claim 状态和关系直接算），不用 LLM。
类比、术语、关联问题只从当前包内的已采纳 Claim/Evidence 生成；不可溯源时留空。

这样 B 的 Script Generator 有素材（有争议、有共识、有证据引用），M3 的术语、
类比与关联问题也会在 finalize 前基于当前包内容生成。

## 不允许做的事

- 不编造 Claim 来填充覆盖度
- 不为让界面好看而合并争议
- 不把 pending 关系当作已判断
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from models import (
    Claim,
    ClaimEvidence,
    Controversy,
    Evidence,
    KnowledgePackage,
    Viewpoint,
)
from models.claim import apply_claim_evidence
from evidence.claim_extractor import extract_claims
from evidence.claim_merger import merge_claims
from evidence.evidence_matcher import match_evidence
from knowledge.package_enrichment import generate_package_enrichment


@dataclass
class BuildReport:
    """构建过程报告。进 Trace，也是 C2-6 的数据来源。"""

    evidence_count: int = 0
    claims_extracted: int = 0
    claims_merged: int = 0
    merge_groups: int = 0
    relations: int = 0
    relations_accepted: int = 0
    relations_pending: int = 0
    relations_analyzed: int = 0      # 实际分析的候选对数
    relations_deferred: int = 0      # 因预算跳过的对数
    budget_truncated: bool = False

    # 分析完整性：B 展示「分析未完成」时要用的
    # 不能只给一个总数字，要能按 Claim 查到
    per_claim_analyzed: dict[str, int] = field(default_factory=dict)
    per_claim_deferred: dict[str, int] = field(default_factory=dict)
    claims_without_analysis: list[str] = field(default_factory=list)
    not_selected_claim_ids: list[str] = field(default_factory=list)
    not_selected_reasons: dict[str, str] = field(default_factory=dict)
    candidate_allocations: dict[str, str] = field(default_factory=dict)
    llm_calls: int = 0
    elapsed_ms: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "evidence_count": self.evidence_count,
            "claims_extracted": self.claims_extracted,
            "claims_merged": self.claims_merged,
            "merge_groups": self.merge_groups,
            "relations": self.relations,
            "relations_accepted": self.relations_accepted,
            "relations_pending": self.relations_pending,
            "relations_analyzed": self.relations_analyzed,
            "relations_deferred": self.relations_deferred,
            "budget_truncated": self.budget_truncated,
            "per_claim_analyzed": self.per_claim_analyzed,
            "per_claim_deferred": self.per_claim_deferred,
            "claims_without_analysis": self.claims_without_analysis,
            "not_selected_claim_ids": self.not_selected_claim_ids,
            "not_selected_reasons": self.not_selected_reasons,
            "candidate_allocations": self.candidate_allocations,
            "llm_calls": self.llm_calls,
            "elapsed_ms": self.elapsed_ms,
            "errors": self.errors,
            "warnings": self.warnings,
        }


def _derive_controversies(
    claims: list[Claim],
    relations: list[ClaimEvidence],
    evidences: list[Evidence],
) -> list[Controversy]:
    """从 disputed 的 Claim 推导争议。

    规则：一条 Claim 被标 disputed，说明同时存在独立支持和独立反驳。
    把支持和反驳的来源分成两个 viewpoint，这就是"双方在争什么"。

    这是**规则推导**，不是 LLM 分析。M2 的 A2-5 会用模型生成更准确的
    争议描述（包括"争的其实是不同层面"这种细微判断）。
    """
    by_id = {e.evidence_id: e for e in evidences}
    out: list[Controversy] = []

    for claim in claims:
        if claim.evidence_status != "disputed":
            continue

        mine = [r for r in relations
                if r.claim_id == claim.claim_id and r.review_status == "accepted"]
        support = [r for r in mine if r.relation == "supports"]
        refute = [r for r in mine if r.relation == "refutes"]

        if not support or not refute:
            continue

        out.append(Controversy(
            controversy_id=f"ct_{claim.claim_id}",
            title=f"关于「{claim.claim_text[:24]}」存在分歧",
            description=(
                f"有 {len(support)} 条材料支持，{len(refute)} 条材料反驳。"
                f"双方都没有压倒性证据，因此标为争议而非结论。"
            ),
            claim_ids=[claim.claim_id],
            evidence_ids=[r.evidence_id for r in support + refute],
            viewpoints=[
                Viewpoint(
                    position="支持这一说法",
                    claim_ids=[claim.claim_id],
                    evidence_ids=[r.evidence_id for r in support],
                ),
                Viewpoint(
                    position="反对或质疑这一说法",
                    claim_ids=[claim.claim_id],
                    evidence_ids=[r.evidence_id for r in refute],
                ),
            ],
        ))
    return out


def _derive_consensus(claims: list[Claim]) -> list[str]:
    """从 supported 的 Claim 推导共识。

    注意：这是"材料中相对一致的观点"，**不是系统最终答案**。
    返回 claim_id 而不是文本，保证可追溯。
    """
    return [c.claim_id for c in claims if c.evidence_status == "supported"]


def _derive_unresolved(claims: list[Claim], evidences: list[Evidence]) -> list[str]:
    """从 insufficient / partially 的 Claim 推导未解问题。"""
    out: list[str] = []
    for c in claims:
        if c.evidence_status == "insufficient":
            out.append(f"「{c.claim_text[:30]}」缺少足够证据，尚无法判断")
        elif c.evidence_status == "partially_supported":
            out.append(f"「{c.claim_text[:30]}」只有单一来源支持，需要更多验证")
    return out


def build_knowledge_package(
    evidences: list[Evidence],
    query: str,
    depth: str = "beginner",
    ledger=None,
) -> tuple[KnowledgePackage, BuildReport]:
    """从材料构建完整知识包。

    Args:
        evidences: 标准化后的 Evidence 列表（content_type 必须是真实形态）
        query: 用户问题，用于抽取时提供上下文
        depth: 初始深度，切深度时走 Depth Adapter 而不是重建包
        ledger: 可选的候选追踪记录器，透传给关系匹配阶段。
                不传时行为与之前一致。

    Returns:
        (已 finalize 的包, 构建报告)

    Raises:
        ValueError: 材料为空
    """
    if not evidences:
        raise ValueError("evidences 为空，无法构建知识包")

    t0 = time.perf_counter()
    report = BuildReport(evidence_count=len(evidences))

    # ① 抽取
    claims, extract_rep = extract_claims(evidences, query)
    report.claims_extracted = len(claims)
    report.llm_calls += extract_rep.calls
    report.errors.extend(extract_rep.errors)
    if extract_rep.budget_exhausted:
        report.budget_truncated = True
        report.warnings.append(
            f"{extract_rep.dropped_materials} 条材料因抽取预算未处理"
        )
        if ledger is not None and extract_rep.dropped_materials:
            # 材料层的「没分析」：这些 Evidence 连 Claim 抽取都没轮到，
            # 与关系层的预算耗尽不是一回事，单独记一条。
            ledger.notes.append(
                f"{extract_rep.dropped_materials} 条材料因抽取预算未分析"
            )
    if not claims:
        raise ValueError("没有抽取到任何 Claim，检查材料质量或 LLM 配置")

    # ② 合并
    merged, merge_rep = merge_claims(claims)
    report.claims_merged = len(merged)
    report.merge_groups = merge_rep.merged_groups

    # ③ 关系匹配
    relations, match_rep = match_evidence(merged, evidences, ledger=ledger)
    report.relations = len(relations)
    report.relations_accepted = match_rep.accepted
    report.relations_pending = match_rep.pending
    report.relations_analyzed = match_rep.candidate_pairs_analyzed
    report.relations_deferred = match_rep.candidate_pairs_deferred
    report.per_claim_analyzed = dict(match_rep.per_claim_analyzed)
    report.per_claim_deferred = dict(match_rep.per_claim_deferred)
    report.claims_without_analysis = list(match_rep.claims_without_analysis)
    report.not_selected_claim_ids = list(match_rep.not_selected_claim_ids)
    report.not_selected_reasons = dict(match_rep.not_selected_reasons)
    report.candidate_allocations = dict(match_rep.candidate_allocations)
    report.llm_calls += (match_rep.candidate_pairs_analyzed + 11) // 12
    if match_rep.budget_truncated:
        report.budget_truncated = True
        report.warnings.append(
            f"候选关系 {match_rep.candidate_pairs_total} 对，"
            f"只分析了 {match_rep.candidate_pairs_analyzed} 对，"
            f"其余 {match_rep.candidate_pairs_deferred} 对标为待判断"
        )

    # ④ 先算 Claim 状态
    #
    # **顺序很关键**：finalize() 要等包组装完才能调，但共识/争议/未解
    # 都依赖 claim.evidence_status。如果先组装再 finalize，
    # 推导时读到的状态全是默认的 insufficient —— 结果就是
    # 「有 5 条 supported，共识却是 0 条」。
    #
    # 所以这里先手动算一遍状态（finalize 会再算一次，结果一致，幂等）。
    by_evidence = {e.evidence_id: e for e in evidences}
    for claim in merged:
        apply_claim_evidence(claim, relations, by_evidence)

    # ⑤ 推导争议、共识、未解问题（此时状态已就绪）
    controversies = _derive_controversies(merged, relations, evidences)
    consensus = _derive_consensus(merged)
    unresolved = _derive_unresolved(merged, evidences)

    # ⑥ 组装
    pkg = KnowledgePackage(
        package_id=f"kp_{int(time.time() * 1000) % 10**10}",
        query=query,
        depth=depth,                       # type: ignore[arg-type]
        evidence=evidences,
        claims=merged,
        claim_evidences=relations,
        controversies=controversies,
        consensus=consensus,
        unresolved_questions=unresolved,
        analogy=None,
        glossary=[],
        related_questions=[],
    )

    # ⑦ 生成有包内来源的增强内容；模型失败时保留兼容的空值。
    analogy, glossary, related_questions, provenance, warnings, enrichment_calls = (
        generate_package_enrichment(pkg)
    )
    pkg.analogy = analogy
    pkg.glossary = glossary
    pkg.related_questions = related_questions
    pkg.trace.append({
        "stage": "knowledge_enrichment",
        "items": provenance,
        "llm_calls": enrichment_calls,
    })
    report.llm_calls += enrichment_calls
    report.warnings.extend(warnings)

    # ⑧ finalize + 校验
    pkg.finalize()
    pkg.assert_ready()

    report.elapsed_ms = int((time.perf_counter() - t0) * 1000)
    report.warnings.extend(pkg.warnings)
    return pkg, report
