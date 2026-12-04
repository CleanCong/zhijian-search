"""追问 grounding 判定。

这是 M3 的产品安全边界测试：

    evidence / inference / unknown 必须由代码判定
    不能由模型自报

重点覆盖两类容易出错的情况：
    1. 有 Evidence 但它 refutes 答案 → 不能判 evidence
    2. Claim 本身 insufficient / disputed → 不能包装成确定事实
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from models.claim import Claim, ClaimEvidence  # noqa: E402
from models.evidence import Evidence  # noqa: E402
from models.knowledge import KnowledgePackage  # noqa: E402
from services.question_grounding import (  # noqa: E402
    Grounding,
    RetrievedContext,
    decide_grounding,
)


def _claim(cid: str, status: str = "supported") -> Claim:
    return Claim(
        claim_id=cid,
        claim_text=f"测试主张 {cid}",
        evidence_status=status,           # type: ignore[arg-type]
    )


def _evidence(eid: str) -> Evidence:
    return Evidence(
        evidence_id=eid,
        source_type="web",                # type: ignore[arg-type]
        source_name="测试来源",
        title=f"测试材料 {eid}",
        content=f"这是 {eid} 的正文内容",
        content_type="web_snippet",       # type: ignore[arg-type]
    )


def _package(claims, evidence, links) -> KnowledgePackage:
    return KnowledgePackage(
        package_id="pkg_test",
        query="测试问题",
        claims=claims,
        evidence=evidence,
        claim_evidences=links,
    )


# ---------------- evidence ----------------

def test_supports_accepted_normal_claim_is_evidence():
    """supports + accepted + 正常 Claim → evidence"""
    c, e = _claim("c1"), _evidence("e1")
    pkg = _package([c], [e], [
        ClaimEvidence(claim_id="c1", evidence_id="e1", relation="supports")
    ])
    ctx = RetrievedContext(claims=[c], evidence=[e])

    d = decide_grounding(ctx, pkg)

    assert d.grounding == Grounding.EVIDENCE
    assert "e1" in d.allowed_evidence_ids
    assert "c1" in d.allowed_claim_ids


def test_evidence_ids_must_belong_to_package():
    """A 返回包外 ID → C 过滤掉，不能据此判 evidence"""
    c, e = _claim("c1"), _evidence("e1")
    pkg = _package([c], [e], [
        ClaimEvidence(claim_id="c1", evidence_id="e1", relation="supports")
    ])
    outside = _evidence("e_outside")
    ctx = RetrievedContext(claims=[c], evidence=[e, outside])

    d = decide_grounding(ctx, pkg)

    assert d.grounding == Grounding.EVIDENCE
    assert "e_outside" not in d.allowed_evidence_ids


# ---------------- inference ----------------

def test_related_claim_without_supporting_evidence_is_inference():
    """有相关 Claim 但没有 supports 关系 → inference"""
    c, e = _claim("c1"), _evidence("e1")
    pkg = _package([c], [e], [
        ClaimEvidence(claim_id="c1", evidence_id="e1", relation="mentions")
    ])
    ctx = RetrievedContext(claims=[c], evidence=[e])

    d = decide_grounding(ctx, pkg)

    assert d.grounding == Grounding.INFERENCE
    assert "c1" in d.allowed_claim_ids


# ---------------- unknown ----------------

def test_empty_context_is_unknown():
    """没检索到材料 → unknown，两个 ID 列表为空"""
    pkg = _package([], [], [])
    d = decide_grounding(RetrievedContext(), pkg)

    assert d.grounding == Grounding.UNKNOWN
    assert d.allowed_evidence_ids == []
    assert d.allowed_claim_ids == []


# ---------------- 坑一：反驳证据 ----------------

def test_refuting_evidence_is_not_evidence():
    """只有 refutes 关系 → 不能判 evidence

    这是最容易错的情况：检索到了 Evidence，
    但它反驳答案而不是支持答案。
    """
    c, e = _claim("c1"), _evidence("e1")
    pkg = _package([c], [e], [
        ClaimEvidence(claim_id="c1", evidence_id="e1", relation="refutes")
    ])
    ctx = RetrievedContext(claims=[c], evidence=[e])

    d = decide_grounding(ctx, pkg)

    assert d.grounding == Grounding.INFERENCE
    # evidence_ids 的语义是「支持答案的证据」，反驳材料必须为空
    assert d.allowed_evidence_ids == []
    # 但排查时要能看到它确实被检索到了
    assert "e1" in d.refuting_evidence_ids
    assert "反驳" in d.reason


def test_review_status_pending_is_not_used():
    """review_status != accepted → 不参与判定"""
    c, e = _claim("c1"), _evidence("e1")
    pkg = _package([c], [e], [
        ClaimEvidence(
            claim_id="c1", evidence_id="e1",
            relation="supports", review_status="pending",   # type: ignore[arg-type]
        )
    ])
    ctx = RetrievedContext(claims=[c], evidence=[e])

    d = decide_grounding(ctx, pkg)

    assert d.grounding == Grounding.INFERENCE
    assert d.allowed_evidence_ids == []      # 未采信的关系不能出现在证据里


# ---------------- 坑二：弱 Claim ----------------

def test_insufficient_claim_is_not_evidence():
    """Claim.evidence_status=insufficient → 最多 inference"""
    c, e = _claim("c1", "insufficient"), _evidence("e1")
    pkg = _package([c], [e], [
        ClaimEvidence(claim_id="c1", evidence_id="e1", relation="supports")
    ])
    ctx = RetrievedContext(claims=[c], evidence=[e])

    d = decide_grounding(ctx, pkg)

    assert d.grounding == Grounding.INFERENCE
    assert "insufficient" in d.reason


def test_disputed_claim_is_not_evidence():
    """Claim.evidence_status=disputed → 最多 inference"""
    c, e = _claim("c1", "disputed"), _evidence("e1")
    pkg = _package([c], [e], [
        ClaimEvidence(claim_id="c1", evidence_id="e1", relation="supports")
    ])
    ctx = RetrievedContext(claims=[c], evidence=[e])

    d = decide_grounding(ctx, pkg)

    assert d.grounding == Grounding.INFERENCE
    assert "disputed" in d.reason


# ---------------- 确定性 ----------------

def test_same_input_same_output():
    """纯函数：同样输入必须得到同样输出"""
    c, e = _claim("c1"), _evidence("e1")
    pkg = _package([c], [e], [
        ClaimEvidence(claim_id="c1", evidence_id="e1", relation="supports")
    ])
    ctx = RetrievedContext(claims=[c], evidence=[e])

    a = decide_grounding(ctx, pkg)
    b = decide_grounding(ctx, pkg)

    assert a.grounding == b.grounding
    assert a.allowed_evidence_ids == b.allowed_evidence_ids
    assert a.allowed_claim_ids == b.allowed_claim_ids


def test_refuting_evidence_never_mixes_into_evidence_ids():
    """同时有 supports 和 refutes → evidence 只认支持材料

    这条是评审指出的核心风险：检索到的材料里混着反驳项，
    不能因为「有支持的」就把反驳项一起塞进 evidence_ids。
    """
    c = _claim("c1")
    e_yes, e_no = _evidence("e1"), _evidence("e2")
    pkg = _package([c], [e_yes, e_no], [
        ClaimEvidence(claim_id="c1", evidence_id="e1", relation="supports"),
        ClaimEvidence(claim_id="c1", evidence_id="e2", relation="refutes"),
    ])
    ctx = RetrievedContext(claims=[c], evidence=[e_yes, e_no])

    d = decide_grounding(ctx, pkg)

    assert d.grounding == Grounding.EVIDENCE
    assert d.allowed_evidence_ids == ["e1"]
    assert "e2" in d.refuting_evidence_ids
    assert "e2" not in d.allowed_evidence_ids


def test_background_evidence_is_not_listed_as_support():
    """supplements / mentions 只算背景，不进 evidence_ids"""
    c = _claim("c1")
    e1, e2 = _evidence("e1"), _evidence("e2")
    pkg = _package([c], [e1, e2], [
        ClaimEvidence(claim_id="c1", evidence_id="e1", relation="supplements"),
        ClaimEvidence(claim_id="c1", evidence_id="e2", relation="mentions"),
    ])
    ctx = RetrievedContext(claims=[c], evidence=[e1, e2])

    d = decide_grounding(ctx, pkg)

    assert d.grounding == Grounding.INFERENCE
    assert d.allowed_evidence_ids == []
    assert set(d.background_evidence_ids) == {"e1", "e2"}


# ---------------- 边界：检索到 Claim ≠ 有推断依据 ----------------

def test_pending_only_with_weak_claim_is_unknown():
    """关系全 pending，Claim 本身也没被采信 → unknown

    检索到了东西不等于有依据。把未核对的材料包装成 inference，
    等于用「推断」的措辞掩盖「没有依据」。
    """
    c, e = _claim("c1", "insufficient"), _evidence("e1")
    pkg = _package([c], [e], [
        ClaimEvidence(
            claim_id="c1", evidence_id="e1",
            relation="supports", review_status="pending",   # type: ignore[arg-type]
        )
    ])
    ctx = RetrievedContext(claims=[c], evidence=[e])

    d = decide_grounding(ctx, pkg)

    assert d.grounding == Grounding.UNKNOWN
    assert d.allowed_claim_ids == []
    assert d.allowed_evidence_ids == []
    assert "未采信" in d.reason


def test_claim_without_any_relation_is_unknown():
    """只有 Claim、没有任何关系、状态也没被采信 → unknown"""
    c = _claim("c1", "insufficient")
    pkg = _package([c], [], [])
    ctx = RetrievedContext(claims=[c])

    d = decide_grounding(ctx, pkg)

    assert d.grounding == Grounding.UNKNOWN
    assert d.allowed_claim_ids == []


def test_strong_claim_alone_is_inference():
    """Claim 状态已是 supported，即使没检索到证据 → inference

    这是刻意保留的口径：evidence_status 由生成阶段根据已采信的
    ClaimEvidence 算出，状态为 supported 说明知识包自己核对过这条主张，
    主张本身就算包内已采信的材料。
    """
    c = _claim("c1", "supported")
    pkg = _package([c], [], [])
    ctx = RetrievedContext(claims=[c])

    d = decide_grounding(ctx, pkg)

    assert d.grounding == Grounding.INFERENCE
    assert d.allowed_claim_ids == ["c1"]
    assert d.allowed_evidence_ids == []
    assert "自身已采信" in d.reason


def test_mentions_only_is_unknown():
    """只有被采信的 mentions → 不足以推断

    「提到过」不说明材料支持或反对，不能当推断依据，只能作背景。
    """
    c, e = _claim("c1", "insufficient"), _evidence("e1")
    pkg = _package([c], [e], [
        ClaimEvidence(claim_id="c1", evidence_id="e1", relation="mentions")
    ])
    ctx = RetrievedContext(claims=[c], evidence=[e])

    d = decide_grounding(ctx, pkg)

    assert d.grounding == Grounding.UNKNOWN
    assert "e1" in d.background_evidence_ids
    assert d.allowed_evidence_ids == []


def test_tampered_context_object_is_ignored():
    """上游返回合法 ID 但对象被改过 → 一律以包内对象为准

    只校验 ID 归属不够：可以拿 c1 这个合法 ID 配一个
    evidence_status=supported 的假对象，骗判定层判成 evidence。
    判定依据必须来自知识包本身。
    """
    pkg_claim = _claim("c1", "insufficient")
    pkg = _package([pkg_claim], [], [])
    fake = _claim("c1", "supported")          # 同 ID，状态被改
    ctx = RetrievedContext(claims=[fake])

    d = decide_grounding(ctx, pkg)

    # 若采信了 ctx 的对象，这里会是 INFERENCE
    assert d.grounding == Grounding.UNKNOWN
    assert d.allowed_claim_ids == []
