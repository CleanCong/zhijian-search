"""知识包构建测试。

重点验证：推导顺序、争议/共识的生成条件、预算报告。
不调真实模型 —— 用构造的 Claim + ClaimEvidence 直接测推导逻辑。
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from models import Claim, ClaimEvidence, Evidence  # noqa: E402
from knowledge.knowledge_builder import (  # noqa: E402
    _derive_consensus,
    _derive_controversies,
    _derive_unresolved,
)
from models.claim import apply_claim_evidence  # noqa: E402


def ev(i: int) -> Evidence:
    return Evidence(evidence_id=f"ev_{i:03d}", source_type="zhihu",
                    content=f"材料{i}", content_type="answer_excerpt",
                    independence_key=f"k{i}")


def claim(cid: str, text: str = "机翼压力差产生升力") -> Claim:
    return Claim(claim_id=cid, claim_text=text, origin_evidence_ids=["ev_000"])


def rel(cid: str, eid: str, relation: str) -> ClaimEvidence:
    return ClaimEvidence(claim_id=cid, evidence_id=eid, relation=relation, confidence=0.9)


# ---------------- 争议推导 ----------------

def test_controversy_only_from_disputed():
    """只有 disputed 才生成争议。"""
    c1 = claim("c1")
    evs = [ev(0), ev(1)]
    rels = [rel("c1", "ev_000", "supports"), rel("c1", "ev_001", "refutes")]
    apply_claim_evidence(c1, rels, {e.evidence_id: e for e in evs})
    assert c1.evidence_status == "disputed"

    cts = _derive_controversies([c1], rels, evs)
    assert len(cts) == 1
    assert len(cts[0].viewpoints) == 2
    assert cts[0].claim_ids == ["c1"]
    # 双方各自带证据
    assert cts[0].viewpoints[0].evidence_ids == ["ev_000"]
    assert cts[0].viewpoints[1].evidence_ids == ["ev_001"]


def test_no_controversy_when_not_disputed():
    c1 = claim("c1")
    evs = [ev(0), ev(1)]
    rels = [rel("c1", "ev_000", "supports"), rel("c1", "ev_001", "supports")]
    apply_claim_evidence(c1, rels, {e.evidence_id: e for e in evs})
    assert c1.evidence_status == "supported"
    assert _derive_controversies([c1], rels, evs) == []


def test_controversy_requires_both_sides():
    """只有反驳没有支持时，状态是 disputed，但构不成"双方观点"。"""
    c1 = claim("c1")
    evs = [ev(0)]
    rels = [rel("c1", "ev_000", "refutes")]
    apply_claim_evidence(c1, rels, {e.evidence_id: e for e in evs})
    assert c1.evidence_status == "disputed"
    assert _derive_controversies([c1], rels, evs) == []   # 缺一侧，不生成


def test_pending_not_counted_in_controversy():
    """pending 关系不能算作任何一方。"""
    c1 = claim("c1")
    evs = [ev(0), ev(1)]
    rels = [
        rel("c1", "ev_000", "supports"),
        ClaimEvidence(claim_id="c1", evidence_id="ev_001", relation="mentions",
                      confidence=None, review_status="pending"),
    ]
    apply_claim_evidence(c1, rels, {e.evidence_id: e for e in evs})
    assert c1.evidence_status == "partially_supported"
    assert _derive_controversies([c1], rels, evs) == []


# ---------------- 共识推导 ----------------

def test_consensus_only_supported():
    c1, c2, c3 = claim("c1"), claim("c2"), claim("c3")
    evs = [ev(i) for i in range(4)]
    by_id = {e.evidence_id: e for e in evs}

    apply_claim_evidence(c1, [rel("c1", "ev_000", "supports"), rel("c1", "ev_001", "supports")], by_id)
    apply_claim_evidence(c2, [rel("c2", "ev_002", "supports")], by_id)
    apply_claim_evidence(c3, [rel("c3", "ev_003", "refutes")], by_id)

    assert c1.evidence_status == "supported"
    assert c2.evidence_status == "partially_supported"
    assert c3.evidence_status == "disputed"

    # 只有 supported 进共识，且返回 claim_id 不是文本
    assert _derive_consensus([c1, c2, c3]) == ["c1"]


def test_consensus_returns_ids_not_text():
    c1 = claim("c1", "很长的命题文本")
    evs = [ev(i) for i in range(2)]
    apply_claim_evidence(c1, [rel("c1", "ev_000", "supports"), rel("c1", "ev_001", "supports")],
                         {e.evidence_id: e for e in evs})
    out = _derive_consensus([c1])
    assert out == ["c1"]
    assert "很长的命题文本" not in out


# ---------------- 未解问题 ----------------

def test_unresolved_from_insufficient_and_partial():
    c1, c2 = claim("c1", "证据不足的说法"), claim("c2", "只有单一来源的说法")
    evs = [ev(0)]
    by_id = {e.evidence_id: e for e in evs}
    apply_claim_evidence(c1, [], by_id)
    apply_claim_evidence(c2, [rel("c2", "ev_000", "supports")], by_id)

    assert c1.evidence_status == "insufficient"
    assert c2.evidence_status == "partially_supported"

    out = _derive_unresolved([c1, c2], evs)
    assert len(out) == 2
    assert any("缺少足够证据" in x for x in out)
    assert any("单一来源" in x for x in out)


def test_supported_claims_not_in_unresolved():
    c1 = claim("c1")
    evs = [ev(i) for i in range(2)]
    apply_claim_evidence(c1, [rel("c1", "ev_000", "supports"), rel("c1", "ev_001", "supports")],
                         {e.evidence_id: e for e in evs})
    assert _derive_unresolved([c1], evs) == []


# ---------------- 构建入口的边界 ----------------

def test_empty_evidences_raises():
    from knowledge import build_knowledge_package
    with pytest.raises(ValueError, match="evidences 为空"):
        build_knowledge_package([], "q")


def test_status_ready_before_derivation():
    """回归：推导必须在算完状态之后。

    如果顺序反了，所有 Claim 都是默认的 insufficient，
    consensus 会是空、unresolved 会是全部 —— 这个 bug 真实发生过。
    """
    c1 = claim("c1")
    evs = [ev(i) for i in range(2)]
    rels = [rel("c1", "ev_000", "supports"), rel("c1", "ev_001", "supports")]

    # 模拟错误顺序：不算状态直接推导
    assert c1.evidence_status == "insufficient"      # 默认值
    assert _derive_consensus([c1]) == []             # 推到空

    # 正确顺序
    apply_claim_evidence(c1, rels, {e.evidence_id: e for e in evs})
    assert c1.evidence_status == "supported"
    assert _derive_consensus([c1]) == ["c1"]
