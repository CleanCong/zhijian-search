"""规则型共识与分歧分析（M1 基础版）。"""

from __future__ import annotations

from dataclasses import dataclass, field

from models import KnowledgePackage


@dataclass
class ConsensusResult:
    current_consensus: list[str] = field(default_factory=list)
    disagreements: list[dict] = field(default_factory=list)
    unresolved_questions: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "current_consensus": self.current_consensus,
            "disagreements": self.disagreements,
            "unresolved_questions": self.unresolved_questions,
            "limitations": self.limitations,
        }


class ConsensusAnalyzer:
    """区分支持共识、证据分歧和无法判断的问题，不做简单多数投票。"""

    def analyze(self, package: KnowledgePackage) -> ConsensusResult:
        consensus = [
            c.claim_id
            for c in package.claims
            if c.evidence_status == "supported"
        ]

        disagreements = []
        for controversy in package.controversies:
            disagreements.append({
                "controversy_id": controversy.controversy_id,
                "claim_ids": controversy.claim_ids,
                "evidence_ids": controversy.evidence_ids,
                "viewpoints": [
                    {"position": v.position, "evidence_ids": v.evidence_ids}
                    for v in controversy.viewpoints
                ],
            })

        unresolved = [
            c.claim_id
            for c in package.claims
            if c.evidence_status in ("insufficient", "partially_supported")
        ]
        unresolved.extend(package.unresolved_questions)

        limitations = [
            "共识不等于事实概率；只有独立支持来源达到约定状态才进入共识。",
            "观点分歧与事实冲突已按 ClaimEvidence 关系区分，pending 未参与判断。",
        ]
        if package.internal_conflicts:
            limitations.append(
                f"发现 {package.internal_conflicts} 处同源支持/反驳冲突，相关来源未计为独立支持或反驳。"
            )

        return ConsensusResult(
            current_consensus=consensus,
            disagreements=disagreements,
            unresolved_questions=list(dict.fromkeys(unresolved)),
            limitations=limitations,
        )
