import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from models import Claim, ClaimEvidence, Evidence, KnowledgePackage
from knowledge.coverage_checker import CoverageChecker
from knowledge.consensus_analyzer import ConsensusAnalyzer


def ev(eid: str, key: str) -> Evidence:
    return Evidence(
        evidence_id=eid,
        source_type="zhihu",
        content=f"{eid} 的实际材料",
        content_type="answer_excerpt",
        independence_key=key,
    )


def test_coverage_identifies_supported_single_and_disputed():
    supported = Claim(claim_id="c1", claim_text="a", claim_type="fact")
    partial = Claim(claim_id="c2", claim_text="b", claim_type="fact")
    disputed = Claim(claim_id="c3", claim_text="c", claim_type="fact")

    evidence = [ev("e1", "k1"), ev("e2", "k2"), ev("e3", "k3"), ev("e4", "k4")]
    relations = [
        ClaimEvidence(claim_id="c1", evidence_id="e1", relation="supports"),
        ClaimEvidence(claim_id="c1", evidence_id="e2", relation="supports"),
        ClaimEvidence(claim_id="c2", evidence_id="e3", relation="supports"),
        ClaimEvidence(claim_id="c3", evidence_id="e4", relation="supports"),
        ClaimEvidence(claim_id="c3", evidence_id="e2", relation="refutes"),
    ]
    package = KnowledgePackage(
        package_id="kp",
        query="q",
        claims=[supported, partial, disputed],
        evidence=evidence,
        claim_evidences=relations,
    ).finalize()

    result = CoverageChecker().check(package)
    assert "c1" in result.covered_claim_ids
    assert "c2" in result.single_source_claim_ids
    assert result.state == "存在争议"


def test_pending_is_not_coverage_support():
    claim = Claim(claim_id="c1", claim_text="待判断")
    evidence = ev("e1", "k1")
    relation = ClaimEvidence(
        claim_id="c1",
        evidence_id="e1",
        relation="mentions",
        confidence=None,
        review_status="pending",
    )
    package = KnowledgePackage(
        package_id="kp",
        query="q",
        claims=[claim],
        evidence=[evidence],
        claim_evidences=[relation],
    ).finalize()

    result = CoverageChecker().check(package)
    assert "c1" in result.missing_evidence_claim_ids
    assert result.state == "证据不足"


def test_absent_counterevidence_or_qualifiers_is_not_reported_as_a_gap():
    claim = Claim(
        claim_id="c1",
        claim_text="压力差能够产生升力",
        claim_type="fact",
    )
    evidence = [ev("e1", "k1"), ev("e2", "k2")]
    relations = [
        ClaimEvidence(claim_id="c1", evidence_id="e1", relation="supports"),
        ClaimEvidence(claim_id="c1", evidence_id="e2", relation="supports"),
    ]
    package = KnowledgePackage(
        package_id="kp",
        query="q",
        claims=[claim],
        evidence=evidence,
        claim_evidences=relations,
    ).finalize()

    result = CoverageChecker().check(package)
    assert result.state == "充分覆盖"
    assert result.missing_counterevidence_claim_ids == []
    assert result.missing_qualifier_claim_ids == []
    assert result.evidence_gaps == []


def test_consensus_keeps_claim_ids_and_disputes():
    supported = Claim(claim_id="c1", claim_text="支持观点")
    disputed = Claim(claim_id="c2", claim_text="争议观点")
    evidence = [ev("e1", "k1"), ev("e2", "k2"), ev("e3", "k3")]
    relations = [
        ClaimEvidence(claim_id="c1", evidence_id="e1", relation="supports"),
        ClaimEvidence(claim_id="c1", evidence_id="e2", relation="supports"),
        ClaimEvidence(claim_id="c2", evidence_id="e3", relation="refutes"),
    ]
    package = KnowledgePackage(
        package_id="kp",
        query="q",
        claims=[supported, disputed],
        evidence=evidence,
        claim_evidences=relations,
    ).finalize()

    result = ConsensusAnalyzer().analyze(package)
    assert result.current_consensus == ["c1"]
    assert "c2" in result.unresolved_questions or not result.unresolved_questions
    assert result.limitations
