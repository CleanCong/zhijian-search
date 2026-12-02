"""A1/A2/Matcher 集成验收。

单元测试保证每个模块自己是对的，这里保证它们拼起来数据关系仍然正确。

五个检查项：
  1. Extract → Merge → Match 能跑通
  2. 所有 ClaimEvidence.claim_id 都在最终 Claim 列表里
  3. id_map 映射正确（不指向不存在的 ID、不自映射、不循环）
  4. evidence_status 与关系数据一致
  5. 合并后 Claim ID 唯一
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from models import Claim, ClaimEvidence, Evidence, KnowledgePackage  # noqa: E402
from models.claim import evaluate_claim_evidence  # noqa: E402
from evidence import evidence_matcher
from evidence.evidence_matcher import match_evidence  # noqa: E402
from evidence.candidate_retriever import Candidate  # noqa: E402
from evidence.claim_extractor import extract_claims  # noqa: E402
from evidence.claim_merger import merge_claims  # noqa: E402


def ev(i: int, text: str = "") -> Evidence:
    return Evidence(
        evidence_id=f"ev_{i:03d}", source_type="zhihu",
        content=text or f"第 {i} 条材料，讲机翼上下压力差产生升力。",
        content_type="answer_excerpt", independence_key=f"k{i}",
        title=f"材料 {i}",
    )


class FakeLLM:
    def __init__(self, payload):
        self.payload = payload
        self.available = True

    def chat_json(self, **kwargs):
        return self.payload


def claim_json(**over):
    base = {
        "claim_text": "机翼通过上下表面压力差产生升力",
        "claim_type": "mechanism",
        "origin_evidence_ids": ["ev_000"],
        "topic": "飞机升力",
    }
    base.update(over)
    return base


def patch_relations(monkeypatch, mapping):
    """mapping: {(claim_id, evidence_id): (relation, confidence)}"""
    def fake(pairs):
        out = []
        for claim, evidence in pairs:
            rel, conf = mapping.get((claim.claim_id, evidence.evidence_id), ("mentions", 0.5))
            out.append({
                "claim_id": claim.claim_id, "evidence_id": evidence.evidence_id,
                "relation": rel, "confidence": conf,
                "rationale": "测试构造", "evidence_quote": "原文片段",
            })
        return out, []
    monkeypatch.setattr(evidence_matcher, "classify_relations", fake)


# ---------------- 1. 端到端 ----------------

def test_pipeline_runs(monkeypatch):
    evidences = [ev(0), ev(1), ev(2)]
    llm = FakeLLM({"claims": [claim_json()]})

    claims, rep1 = extract_claims(evidences, "飞机为什么能飞", llm=llm)
    merged, rep2 = merge_claims(claims)
    patch_relations(monkeypatch, {})
    rels, rep3 = evidence_matcher.match_evidence(merged, evidences, allow_llm=True)

    assert rep1.output_count == len(claims)
    assert len(merged) <= len(claims)
    assert rep3.candidate_count >= 0
    assert isinstance(rels, list)


# ---------------- 2. 引用完整性（硬约束） ----------------

def test_all_claim_evidence_ids_exist(monkeypatch):
    """ClaimEvidence.claim_id 必须都在最终 Claim 列表里。"""
    evidences = [ev(i) for i in range(4)]
    llm = FakeLLM({"claims": [claim_json()]})
    claims, _ = extract_claims(evidences, llm=llm)
    merged, _ = merge_claims(claims)
    patch_relations(monkeypatch, {})
    rels, _ = evidence_matcher.match_evidence(merged, evidences)

    final_ids = {c.claim_id for c in merged}
    dangling = [r for r in rels if r.claim_id not in final_ids]
    assert dangling == [], f"悬空引用：{[(r.claim_id, r.evidence_id) for r in dangling]}"


def test_all_evidence_ids_exist(monkeypatch):
    evidences = [ev(i) for i in range(4)]
    llm = FakeLLM({"claims": [claim_json()]})
    claims, _ = extract_claims(evidences, llm=llm)
    merged, _ = merge_claims(claims)
    patch_relations(monkeypatch, {})
    rels, _ = evidence_matcher.match_evidence(merged, evidences)

    ev_ids = {e.evidence_id for e in evidences}
    assert all(r.evidence_id in ev_ids for r in rels)


# ---------------- 3. id_map 正确性 ----------------

def test_id_map_multi_round():
    """a,b,c,d 全部同义 → 都映射到 a，无自映射、无循环。"""
    from evidence.claim_merger import merge_claims as m

    c1 = Claim(claim_id="a", claim_text="机翼产生升力", origin_evidence_ids=["ev_000"])
    c2 = Claim(claim_id="b", claim_text="机翼产生升力", origin_evidence_ids=["ev_001"])
    c3 = Claim(claim_id="c", claim_text="机翼产生升力", origin_evidence_ids=["ev_002"])
    c4 = Claim(claim_id="d", claim_text="机翼产生升力", origin_evidence_ids=["ev_003"])
    out, rep = m([c1, c2, c3, c4])

    assert len(out) == 1
    assert out[0].claim_id == "a"
    assert rep.id_map == {"b": "a", "c": "a", "d": "a"}
    # 保留项不需要映射
    assert "a" not in rep.id_map
    # 不指向不存在的 ID
    final_ids = {c.claim_id for c in out}
    assert all(v in final_ids for v in rep.id_map.values())
    # 无自映射、无循环
    for k, v in rep.id_map.items():
        assert k != v
        assert rep.id_map.get(v) != k


def test_merged_claim_ids_unique():
    a = Claim(claim_id="c1", claim_text="机翼产生升力", origin_evidence_ids=["ev_000"])
    b = Claim(claim_id="c2", claim_text="机翼产生升力", origin_evidence_ids=["ev_001"])
    c = Claim(claim_id="c3", claim_text="起落架需要检查", origin_evidence_ids=["ev_002"])
    out, _ = merge_claims([a, b, c])
    ids = [x.claim_id for x in out]
    assert len(ids) == len(set(ids))


def test_id_map_empty_when_no_duplicate():
    a = Claim(claim_id="c1", claim_text="机翼产生升力", origin_evidence_ids=["ev_000"])
    b = Claim(claim_id="c2", claim_text="起落架需要检查", origin_evidence_ids=["ev_001"])
    _, rep = merge_claims([a, b])
    assert rep.id_map == {}


# ---------------- 4. 状态与关系一致 ----------------

def test_status_matches_relations(monkeypatch):
    """finalize 算出的状态，必须和手工按关系推的一致。"""
    evidences = [ev(0), ev(1), ev(2)]
    llm = FakeLLM({"claims": [claim_json()]})
    claims, _ = extract_claims(evidences, llm=llm)
    merged, _ = merge_claims(claims)

    cid = merged[0].claim_id
    patch_relations(monkeypatch, {
        (cid, "ev_000"): ("supports", 0.95),
        (cid, "ev_001"): ("refutes", 0.9),
    })
    rels, _ = evidence_matcher.match_evidence(merged, evidences)

    pkg = KnowledgePackage(package_id="kp", query="q", claims=merged,
                           evidence=evidences, claim_evidences=rels).finalize()

    # 手工复算一遍
    manual = evaluate_claim_evidence(merged[0], rels, {e.evidence_id: e for e in evidences})
    assert merged[0].evidence_status == manual["status"]
    assert merged[0].independent_source_count == manual["independent_support_count"]
    assert merged[0].refuting_source_count == manual["independent_refute_count"]


def test_refute_creates_disputed(monkeypatch):
    evidences = [ev(0), ev(1)]
    llm = FakeLLM({"claims": [claim_json()]})
    claims, _ = extract_claims(evidences, llm=llm)
    merged, _ = merge_claims(claims)
    cid = merged[0].claim_id
    patch_relations(monkeypatch, {
        (cid, "ev_000"): ("supports", 0.95),
        (cid, "ev_001"): ("refutes", 0.92),
    })
    rels, _ = evidence_matcher.match_evidence(merged, evidences)

    pkg = KnowledgePackage(package_id="kp", query="q", claims=merged,
                           evidence=evidences, claim_evidences=rels).finalize()
    assert merged[0].evidence_status == "disputed"
    assert merged[0].display_confidence == "low"
    assert pkg.internal_conflicts == 0


def test_same_source_conflict_survives_package_finalize_without_counting():
    claim = Claim(claim_id="c_same_source", claim_text="机翼压力差产生升力")
    support = ev(0)
    refute = ev(1)
    refute.independence_key = support.independence_key
    relations = [
        ClaimEvidence(
            claim_id=claim.claim_id,
            evidence_id=support.evidence_id,
            relation="supports",
            confidence=0.92,
            review_status="accepted",
        ),
        ClaimEvidence(
            claim_id=claim.claim_id,
            evidence_id=refute.evidence_id,
            relation="refutes",
            confidence=0.91,
            review_status="accepted",
        ),
    ]

    package = KnowledgePackage(
        package_id="kp_same_source_conflict",
        query="飞机为什么能飞",
        claims=[claim],
        evidence=[support, refute],
        claim_evidences=relations,
    ).finalize()

    package.assert_ready()
    assert claim.evidence_status == "insufficient"
    assert claim.independent_source_count == 0
    assert claim.refuting_source_count == 0
    assert package.internal_conflicts == 1
    assert any("内部同时存在支持与反驳" in warning for warning in package.warnings)


def test_no_relations_means_insufficient(monkeypatch):
    evidences = [ev(0)]
    llm = FakeLLM({"claims": [claim_json()]})
    claims, _ = extract_claims(evidences, llm=llm)
    merged, _ = merge_claims(claims)
    patch_relations(monkeypatch, {})          # 全部判 mentions
    rels, _ = evidence_matcher.match_evidence(merged, evidences)

    pkg = KnowledgePackage(package_id="kp", query="q", claims=merged,
                           evidence=evidences, claim_evidences=rels).finalize()
    assert merged[0].evidence_status == "insufficient"


# ---------------- 5. 边界：合并后再匹配，引用不会断 ----------------

def test_merge_before_match_keeps_references(monkeypatch):
    """先合并再匹配是正确顺序，这里验证它确实不会断链。"""
    evidences = [ev(i) for i in range(3)]
    # 抽两条同义的，会被合并
    llm = FakeLLM({"claims": [claim_json(), claim_json()]})
    claims, _ = extract_claims(evidences, llm=llm)
    assert len(claims) == 2
    merged, rep = merge_claims(claims)
    assert len(merged) == 1
    assert rep.id_map                     # 确实合并了

    patch_relations(monkeypatch, {})
    rels, _ = evidence_matcher.match_evidence(merged, evidences)
    # 合并后的内容不应该出现在关系里
    assert all(r.claim_id not in rep.id_map for r in rels)


# ---------------- 预算截断与统计口径 ----------------

def test_relation_counts_exclude_pending(monkeypatch):
    """pending 的占位 mentions 不能算进 relation_counts。

    如果不排除，报告会显示「58 条仅提及」，而模型实际只判了 6 条 ——
    数字骗人，而且会让人误以为关系判断做得比实际多。
    """
    claims = [Claim(claim_id=f"c{i}", claim_text=f"机翼压力差产生升力第{i}种说法",
                    origin_evidence_ids=["ev_000"]) for i in range(10)]
    evidences = [ev(i, f"机翼压力差产生升力，第{i}条材料补充说明") for i in range(8)]

    patch_relations(monkeypatch, {})          # 全部 mentions, conf 0.5
    rels, rep = match_evidence(claims, evidences, top_n=8, max_pairs=12)

    assert rep.budget_truncated is True
    assert rep.candidate_pairs_deferred > 0
    # 核心断言：关系分布合计 = 实际分析的对数
    assert sum(rep.relation_counts.values()) == rep.candidate_pairs_analyzed
    # pending 记录仍然保留在 ClaimEvidence 里，只是不进统计
    assert rep.pending == rep.candidate_pairs_deferred
    assert all(r.confidence is None for r in rels if r.review_status == "pending")


def test_pending_not_counted_in_status(monkeypatch):
    """pending 关系不参与 Claim 状态计算。"""
    claims = [Claim(claim_id="c1", claim_text="机翼压力差产生升力",
                    origin_evidence_ids=["ev_000"])]
    evidences = [ev(i, f"机翼压力差产生升力，材料{i}") for i in range(3)]

    # 全部 pending（模型不可用场景）
    patch_relations(monkeypatch, {})
    rels, rep = match_evidence(claims, evidences, top_n=8, allow_llm=False)
    pkg = KnowledgePackage(package_id="kp", query="q", claims=claims,
                           evidence=evidences, claim_evidences=rels).finalize()
    assert claims[0].evidence_status == "insufficient"
    assert claims[0].independent_source_count == 0


# ---------------- pending 的数据结构不变量 ----------------

def test_pending_record_invariants(monkeypatch):
    """pending 记录必须满足：relation 是占位 mentions、confidence 为 None。

    为什么要在数据层也断言，而不只检查报表：
    报表等式只保证「统计没错」，但如果某处把 pending 的 relation 改成了
    supports，统计仍然对得上，语义却已经错了。两个层次都要守。

    已知技术债：relation 目前用 "mentions" 兼作占位值，
    将来应改为可空或 "unknown"，届时本条断言要同步更新。
    """
    claims = [Claim(claim_id=f"c{i}", claim_text=f"机翼压力差产生升力第{i}种说法",
                    origin_evidence_ids=["ev_000"]) for i in range(6)]
    evidences = [ev(i, f"机翼压力差产生升力，材料{i}") for i in range(6)]

    patch_relations(monkeypatch, {})
    rels, rep = match_evidence(claims, evidences, top_n=8, max_pairs=6)

    pending = [r for r in rels if r.review_status == "pending"]
    assert pending, "本用例应当产生 pending 记录"

    for r in pending:
        assert r.relation == "mentions", "pending 占位值必须是 mentions"
        assert r.confidence is None, "pending 不应有置信度"
        assert r.rationale, "pending 必须写明未分析的原因"

    # 已判定的记录必须有置信度
    for r in rels:
        if r.review_status != "pending":
            assert r.confidence is not None


def test_relation_distribution_equation(monkeypatch):
    """可校验等式：关系分布合计 == 实际分析对数。

    只要 pending 占位混进分布，这条就红。
    """
    claims = [Claim(claim_id=f"c{i}", claim_text=f"机翼压力差产生升力第{i}种说法",
                    origin_evidence_ids=["ev_000"]) for i in range(8)]
    evidences = [ev(i, f"机翼压力差产生升力，材料{i}") for i in range(8)]
    patch_relations(monkeypatch, {})
    _, rep = match_evidence(claims, evidences, top_n=8, max_pairs=12)
    assert sum(rep.relation_counts.values()) == rep.candidate_pairs_analyzed
    assert rep.candidate_pairs_analyzed + rep.candidate_pairs_deferred == rep.candidate_pairs_total


# ---------------- Q1-a：预算分配的覆盖公平性 ----------------

def test_no_claim_starved_by_budget(monkeypatch):
    """M1 上限为 12 条：入选 Claim 不可饥饿，未入选 Claim 必须明确记录。"""
    claims = [
        Claim(claim_id=f"c{i}", claim_text=f"机翼压力差产生升力第{i}种说法，内容足够长以便匹配",
              origin_evidence_ids=["ev_000"])
        for i in range(20)
    ]
    evidences = [
        ev(i, f"机翼压力差产生升力，第{i}条材料补充说明")
        for i in range(10)
    ]

    patch_relations(monkeypatch, {})
    rels, rep = match_evidence(claims, evidences, top_n=8)

    # 预算没超
    assert rep.candidate_pairs_analyzed <= rep.candidate_pairs_total
    # 入选 Claim 均有分析机会
    assert len(rep.unselected_claim_ids) == 8
    assert all(
        rep.per_claim_analyzed[c.claim_id] >= 1
        for c in claims
        if c.claim_id not in rep.unselected_claim_ids
    )


def test_claim_cap_applies_even_when_candidates_fit_budget(monkeypatch):
    claims = [
        Claim(claim_id=f"c{i}", claim_text=f"机翼压力差产生升力第{i}种说法",
              topic="飞机升力")
        for i in range(13)
    ]
    evidences = [ev(0)]
    patch_relations(monkeypatch, {})

    _, rep = match_evidence(claims, evidences, max_pairs=36)

    assert rep.candidate_pairs_total == 13
    assert rep.candidate_pairs_analyzed == 12
    assert rep.candidate_pairs_deferred == 1
    assert len(rep.not_selected_claim_ids) == 1
    excluded = rep.not_selected_claim_ids[0]
    assert "上限为 12" in rep.not_selected_reasons[excluded]
    assert rep.to_dict()["not_selected_claim_ids"] == rep.not_selected_claim_ids
    assert rep.to_dict()["not_selected_reasons"][excluded]
    assert len(rep.candidate_allocations) == 13


def test_second_round_prioritizes_uncovered_direction_without_predicting_relation(monkeypatch):
    claim = Claim(claim_id="c1", claim_text="压力差能够产生升力")
    evidences = [
        ev(0, "材料明确证明压力差能够产生升力。"),
        ev(1, "材料支持压力差产生升力。"),
        ev(2, "材料不能证明压力差产生升力。"),
        ev(3, "材料补充了相关背景。"),
        ev(4, "材料描述机翼和气流。"),
    ]
    candidates = [
        Candidate("c1", f"ev_{i:03d}", score, [])
        for i, score in enumerate([0.99, 0.90, 0.80, 0.70, 0.60])
    ]
    monkeypatch.setattr(evidence_matcher, "retrieve_candidates", lambda *_a, **_k: candidates)
    patch_relations(monkeypatch, {})

    _, rep = match_evidence([claim], evidences, max_pairs=3)

    reason = rep.candidate_allocations["c1::ev_002"]
    assert "补充尚未覆盖的方向（候选材料待判，非预判关系）" in reason
    assert "c1::ev_003" in rep.candidate_allocations
    assert rep.candidate_allocations["c1::ev_003"].startswith("未入选：")


def test_second_round_uses_first_round_judgment_to_seek_opposite_direction(monkeypatch):
    claim = Claim(claim_id="c1", claim_text="压力差能够产生升力")
    evidences = [
        ev(0, "材料支持压力差产生升力。"),
        ev(1, "材料支持压力差产生升力的机制。"),
        ev(2, "材料不能证明压力差产生升力。"),
        ev(3, "相关背景内容。"),
        ev(4, "另一个相关背景内容。"),
        ev(5, "材料明确支持压力差产生升力。"),
    ]
    candidates = [
        Candidate("c1", f"ev_{i:03d}", score, [])
        for i, score in enumerate([0.99, 0.90, 0.80, 0.70, 0.60, 0.10])
    ]
    monkeypatch.setattr(evidence_matcher, "retrieve_candidates", lambda *_a, **_k: candidates)
    calls = []

    def classify(pairs):
        calls.append(pairs)
        if len(calls) == 1:
            return [{
                "claim_id": "c1",
                "evidence_id": evidence.evidence_id,
                "relation": "refutes",
                "confidence": 0.92,
                "rationale": "测试反驳方向",
            } for _, evidence in pairs], []
        return [{
            "claim_id": claim.claim_id,
            "evidence_id": evidence.evidence_id,
            "relation": "mentions",
            "confidence": 0.85,
        } for claim, evidence in pairs], []

    monkeypatch.setattr(evidence_matcher, "classify_relations", classify)
    _, report = match_evidence([claim], evidences, max_pairs=3)

    # 第一轮实际判为 refutes，第二轮应优先探查 supports，而不是继续找反驳措辞。
    assert len(calls) == 2
    assert [evidence.evidence_id for _, evidence in calls[1]] == ["ev_005"]
    assert report.candidate_allocations["c1::ev_005"].startswith(
        "补充尚未覆盖的方向"
    )
    assert report.candidate_allocations["c1::ev_002"].startswith("未入选：")


def test_caller_cannot_raise_analysis_or_call_budget(monkeypatch):
    claim = Claim(claim_id="c1", claim_text="机翼压力差产生升力")
    evidences = [ev(i) for i in range(40)]
    patch_relations(monkeypatch, {})

    _, rep = match_evidence([claim], evidences, top_n=40, max_pairs=1000)

    assert rep.candidate_pairs_total == 40
    # 两阶段分配需要先看基础轮结果；剩余可用模型批次决定第二轮上限。
    assert rep.candidate_pairs_analyzed == 26
    assert rep.candidate_pairs_deferred == 14


def test_base_quota_respected(monkeypatch):
    """每条 Claim 先拿 2 个，剩余才按分数分。"""
    claims = [Claim(claim_id=f"c{i}", claim_text=f"机翼压力差产生升力{i}，描述足够长",
                    origin_evidence_ids=["ev_000"]) for i in range(12)]
    evidences = [ev(i, f"机翼压力差产生升力，材料{i}") for i in range(8)]

    patch_relations(monkeypatch, {})
    rels, rep = match_evidence(claims, evidences, top_n=8)

    # 12 条 × 2 = 24 是基础配额，剩下的 12 对按分数分
    assert all(rep.per_claim_analyzed[c] >= 2 for c in rep.per_claim_analyzed)


def test_per_claim_deferred_recorded(monkeypatch):
    """被跳过的候选要按 Claim 记下来，否则 Trace 说不清谁没查。"""
    claims = [Claim(claim_id=f"c{i}", claim_text=f"机翼压力差产生升力{i}，描述足够长以便匹配",
                    origin_evidence_ids=["ev_000"]) for i in range(10)]
    evidences = [ev(i, f"机翼压力差产生升力，材料{i}") for i in range(8)]

    patch_relations(monkeypatch, {})
    rels, rep = match_evidence(claims, evidences, top_n=8)

    assert rep.budget_truncated is True
    total_deferred = sum(rep.per_claim_deferred.values())
    assert total_deferred == rep.candidate_pairs_deferred
    # analyzed + deferred == total
    assert rep.candidate_pairs_analyzed + rep.candidate_pairs_deferred == rep.candidate_pairs_total


def test_allow_llm_false_marks_all_unanalyzed(monkeypatch):
    """不启用模型时，所有 Claim 都要标成未分析，不能留空 dict。"""
    claims = [Claim(claim_id="c1", claim_text="机翼压力差产生升力，描述足够长",
                    origin_evidence_ids=["ev_000"])]
    evidences = [ev(i, f"机翼压力差产生升力，材料{i}") for i in range(5)]

    rels, rep = match_evidence(claims, evidences, allow_llm=False)
    assert rep.per_claim_analyzed == {"c1": 0}
    assert rep.claims_without_analysis == ["c1"]


# ---------------- Q1-b：未入选 vs 尚未分析，语义必须分开 ----------------

def test_not_selected_only_counts_capped_claims(monkeypatch):
    """not_selected_claim_ids 只记「因 12 条上限主动未入选」的。

    没有召回候选的 Claim 属于「尚未分析」，进 claims_without_analysis。
    两者混在一起，前端会把「压根没找到材料」显示成「未纳入本轮」，
    用户以为是系统主动选的 —— 实际是没搜到。
    """
    # 20 条 Claim，但只有前 5 条和材料相关（能召回候选）
    claims = []
    for i in range(20):
        if i < 5:
            text = f"机翼压力差产生升力第{i}种说法，和材料高度相关"
        else:
            text = f"完全无关的话题第{i}号，讲的是做饭和旅游"
        claims.append(Claim(claim_id=f"c{i}", claim_text=text, origin_evidence_ids=["ev_000"]))

    evidences = [ev(i, "机翼压力差产生升力，这是航空原理的核心") for i in range(10)]

    patch_relations(monkeypatch, {})
    rels, rep = match_evidence(claims, evidences, top_n=8)

    # 两类必须互斥 —— 这是本用例的核心断言。
    # 不断言「一定有没有候选的 Claim」：retriever 有长度加成，
    # 不相关的文本也可能召回候选，这是检索层的行为不是本用例要测的。
    assert not (set(rep.not_selected_claim_ids) & set(rep.claims_without_analysis))

    # 未入选的必须都带原因
    for cid in rep.not_selected_claim_ids:
        assert rep.not_selected_reasons.get(cid), f"{cid} 未入选却没给原因"


def test_not_selected_reasons_present(monkeypatch):
    """未入选的必须带原因 —— 只给 ID 答不出「为什么没分析」。"""
    claims = [Claim(claim_id=f"c{i}",
                    claim_text=f"机翼压力差产生升力第{i}种说法，和材料高度相关",
                    origin_evidence_ids=["ev_000"]) for i in range(20)]
    evidences = [ev(i, "机翼压力差产生升力，这是航空原理的核心") for i in range(10)]

    patch_relations(monkeypatch, {})
    rels, rep = match_evidence(claims, evidences, top_n=8)

    for cid in rep.not_selected_claim_ids:
        assert cid in rep.not_selected_reasons
        assert rep.not_selected_reasons[cid]


def test_each_claim_in_exactly_one_bucket(monkeypatch):
    """每条 Claim 只能落在一种状态里，不能既未入选又没分析。"""
    claims = [Claim(claim_id=f"c{i}",
                    claim_text=f"机翼压力差产生升力第{i}种说法，和材料相关",
                    origin_evidence_ids=["ev_000"]) for i in range(20)]
    evidences = [ev(i, "机翼压力差产生升力") for i in range(10)]

    patch_relations(monkeypatch, {})
    _, rep = match_evidence(claims, evidences, top_n=8)

    all_ids = {f"c{i}" for i in range(20)}
    buckets = {
        "未入选": set(rep.not_selected_claim_ids),
        "未分析": set(rep.claims_without_analysis),
        "已分析": {cid for cid, n in rep.per_claim_analyzed.items() if n > 0},
    }

    # 三个集合两两互斥 —— 用 combinations 全查，
    # 手写两行容易漏（第一次就漏了「未分析 vs 已分析」）
    from itertools import combinations
    for (na, sa), (nb, sb) in combinations(buckets.items(), 2):
        overlap = sa & sb
        assert not overlap, f"「{na}」与「{nb}」重叠：{sorted(overlap)[:5]}"

    # 合起来必须覆盖全部 Claim —— 不能有 Claim 落在三个集合之外
    union = set().union(*buckets.values())
    assert union == all_ids, f"未被任何状态覆盖：{sorted(all_ids - union)[:5]}"

    # 也不能多出包里不存在的 ID
    assert union <= all_ids
