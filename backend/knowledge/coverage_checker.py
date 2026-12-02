"""KnowledgePackage 覆盖度检查（M1 基础版）。"""

from __future__ import annotations

from dataclasses import dataclass, field

from models import Claim, Evidence, KnowledgePackage


@dataclass
class CoverageResult:
    state: str
    covered_claim_ids: list[str] = field(default_factory=list)
    missing_evidence_claim_ids: list[str] = field(default_factory=list)
    single_source_claim_ids: list[str] = field(default_factory=list)
    missing_counterevidence_claim_ids: list[str] = field(default_factory=list)
    missing_qualifier_claim_ids: list[str] = field(default_factory=list)
    unresolved_claim_ids: list[str] = field(default_factory=list)
    evidence_gaps: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "state": self.state,
            "covered_claim_ids": self.covered_claim_ids,
            "missing_evidence_claim_ids": self.missing_evidence_claim_ids,
            "single_source_claim_ids": self.single_source_claim_ids,
            "missing_counterevidence_claim_ids": self.missing_counterevidence_claim_ids,
            "missing_qualifier_claim_ids": self.missing_qualifier_claim_ids,
            "unresolved_claim_ids": self.unresolved_claim_ids,
            "evidence_gaps": self.evidence_gaps,
        }


class CoverageChecker:
    """识别问题、关键命题、单一证据、反方证据和限定条件缺口。"""

    def check(self, package: KnowledgePackage) -> CoverageResult:
        if not package.claims:
            return CoverageResult(
                state="未覆盖",
                evidence_gaps=["没有抽取到任何 Claim，无法判断问题覆盖情况"],
            )

        covered: list[str] = []
        missing: list[str] = []
        single: list[str] = []
        no_counterevidence: list[str] = []
        no_qualifiers: list[str] = []

        for claim in package.claims:
            if claim.evidence_status == "supported":
                covered.append(claim.claim_id)
            if claim.evidence_status in ("insufficient", "partially_supported"):
                missing.append(claim.claim_id)
            if claim.evidence_status == "partially_supported":
                single.append(claim.claim_id)
            if claim.evidence_status != "disputed":
                no_counterevidence.append(claim.claim_id)
            if not claim.qualifiers and claim.claim_type in ("fact", "mechanism"):
                no_qualifiers.append(claim.claim_id)

        disputed = [c.claim_id for c in package.claims if c.evidence_status == "disputed"]
        unresolved = [c.claim_id for c in package.claims if c.evidence_status in (
            "insufficient",
            "partially_supported",
        )]

        if disputed:
            state = "存在争议"
        elif missing:
            state = "证据不足" if len(missing) == len(package.claims) else "部分覆盖"
        elif not covered:
            state = "未覆盖"
        else:
            state = "充分覆盖"

        gaps = []
        for claim in package.claims:
            if claim.claim_id in missing:
                gaps.append(f"{claim.claim_id}: 缺少足够独立证据")
            if claim.claim_id in no_counterevidence:
                gaps.append(f"{claim.claim_id}: 缺少反方证据")
            if claim.claim_id in no_qualifiers:
                gaps.append(f"{claim.claim_id}: 缺少适用限定条件")

        return CoverageResult(
            state=state,
            covered_claim_ids=covered,
            missing_evidence_claim_ids=missing,
            single_source_claim_ids=single,
            missing_counterevidence_claim_ids=no_counterevidence,
            missing_qualifier_claim_ids=no_qualifiers,
            unresolved_claim_ids=unresolved,
            evidence_gaps=gaps,
        )
